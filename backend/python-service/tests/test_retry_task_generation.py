import json
import re
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from schemas.common import TaskType
from schemas.retry_tasks import IncorrectTaskInfo, NewCorrectTask
from schemas.test_results import TaskEvaluationScore, TestResultsRequest

from guardrails.grammar import validate_answer_and_grammar
from guardrails.output_validation import (
    OutputValidationError,
    validate_generated_explanation,
    validate_generated_retry_task,
)
from guardrails.semantic_validation import validate_retry_task_semantics
from services.retry_tasks.explain import (
    _explanation_cache_payload,
    generate_explanation,
    generate_validated_explanation,
)
from services.retry_tasks.fallback import fallback_retry_task
from services.retry_tasks.generate import generate_retry_task, generate_validated_retry_task
from services.test_results.evaluation import _apply_certain_grades


def _client_response(response):
    client = AsyncMock()
    client.generate.return_value = response
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=client)
    context.__aexit__ = AsyncMock(return_value=None)
    return client, context


class RetryTaskGenerationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.original = IncorrectTaskInfo(
            id=1,
            name="What does 'ephemeral' mean?",
            topic="Vocabulary",
            task_type=TaskType.MULTIPLE_CHOICE,
            answer="short-lived",
            options=["rare", "short-lived", "beautiful", "dangerous"],
        )
        self.question = {
            "name": "Which word means 'careful and exact'?",
            "answer": "precise",
            "topic": "Vocabulary",
            "task_type": "MULTIPLE_CHOICE",
            "options": ["precise", "clumsy", "vast", "dull"],
        }

    def test_explanation_uses_exact_stored_gap_answer_and_allows_english(self):
        original = IncorrectTaskInfo(
            id=2,
            name="She _ TV right now.",
            topic="Grammar",
            task_type=TaskType.GAP_FILLING,
            answer="is watching",
        )
        result = validate_generated_explanation({
            "correct_answer": "is playing",
            "explanation": "Выражение right now указывает на действие в данный момент. "
                           "Здесь нужна форма Present Continuous.",
        }, original)
        self.assertIn("Present Continuous", result.explanation)
        self.assertTrue(result.explanation.endswith("Правильный ответ: is watching."))

    def test_legacy_explanation_can_resolve_a_given_option_without_a_key(self):
        original = self.original.model_copy(update={"answer": None})
        result = validate_generated_explanation({
            "correct_answer": "SHORT-LIVED",
            "explanation": "Слово ephemeral описывает то, что существует совсем недолго.",
        }, original)
        self.assertTrue(result.explanation.endswith("Правильный ответ: short-lived."))

    def test_explanation_rejects_answer_label_in_model_prose(self):
        with self.assertRaisesRegex(OutputValidationError, "without an answer label"):
            validate_generated_explanation({
                "explanation": "Слово описывает то, что существует недолго. "
                               "Правильный ответ: ancient.",
            }, self.original)

    def test_explanation_cache_depends_on_key_and_options(self):
        for update in ({"answer": "rare"}, {"options": []}):
            with self.subTest(update=update):
                self.assertNotEqual(
                    _explanation_cache_payload(self.original, "English"),
                    _explanation_cache_payload(
                        self.original.model_copy(update=update), "English"
                    ),
                )

    async def test_old_context_instruction_gets_a_limited_explanation_and_exact_key(self):
        original = self.original.model_copy(update={
            "name": "Choose the best adjective for the following passage.",
            "answer": "precise",
            "options": ["precise", "clumsy", "vast", "dull"],
        })
        with patch("services.retry_tasks.explain.OllamaClient") as client:
            result = await generate_validated_explanation(original, "English")
        client.assert_not_called()
        self.assertIn("нет текста", result.explanation)
        self.assertTrue(result.explanation.endswith("Правильный ответ: precise."))

    async def test_explanation_prompt_passes_key_and_options_but_only_asks_for_prose(self):
        client, context = _client_response("{}")
        with patch("services.retry_tasks.explain.OllamaClient", return_value=context):
            await generate_explanation(self.original, "English")
        prompt = client.generate.await_args.args[0]
        self.assertIn("<untrusted label=\"answer_key\">\nshort-lived", prompt)
        self.assertIn('"rare", "short-lived", "beautiful", "dangerous"', prompt)
        self.assertEqual(
            client.generate.await_args.kwargs["format"]["required"], ["explanation"]
        )

    def test_choice_requires_a_real_stem_and_ui_safe_options(self):
        invalid = (
            {"name": "Choose the correct preposition to complete the sentence."},
            {"name": "The parcel was sent from _ to _."},
            {"options": ["precise", "small, fast", "vast", "dull"]},
            {"options": ["precise", "acting  carefully", "Acting carefully", "dull"]},
        )
        for update in invalid:
            with self.subTest(update=update), self.assertRaises(OutputValidationError):
                validate_generated_retry_task({**self.question, **update}, self.original)

    def test_accepts_self_contained_question_and_single_gap_choice(self):
        for name in (self.question["name"], "The measurements were _ to the millimetre."):
            with self.subTest(name=name):
                validated = validate_generated_retry_task(
                    {**self.question, "name": name}, self.original
                )
                self.assertEqual(validated.name, name)

    def test_a_heading_does_not_make_an_old_gap_a_new_exercise(self):
        original = self.original.model_copy(update={
            "task_type": TaskType.GAP_FILLING,
            "name": "Complete: A stitch in time saves _.",
        })
        candidate = {
            "name": "A stitch in time saves _.", "answer": "nine",
            "topic": original.topic, "options": [], "task_type": original.task_type.value,
        }
        with self.assertRaisesRegex(OutputValidationError, "different from the original"):
            validate_generated_retry_task(candidate, original)
        candidate["name"] = "Complete the proverb: Every cloud has a silver _."
        with self.assertRaisesRegex(OutputValidationError, "instruction prefix"):
            validate_generated_retry_task(candidate, original)

    def test_grammar_only_checks_a_filled_key_not_the_distractors(self):
        task = NewCorrectTask(
            name="The baby's first _ was 'mama'.",
            answer="word",
            topic="Vocabulary",
            task_type=TaskType.MULTIPLE_CHOICE,
            options=["word", "step", "laugh", "smile"],
        )
        with patch("guardrails.grammar._issues", return_value=[]) as issues:
            validate_answer_and_grammar(task)
        issues.assert_called_once_with("The baby's first word was 'mama'.")

    async def test_choice_schema_requires_real_stem_and_three_unique_distractors(self):
        client, context = _client_response("{}")
        with patch("services.retry_tasks.generate.OllamaClient", return_value=context):
            await generate_retry_task(self.original, "English", [])
        schema = client.generate.await_args.kwargs["format"]
        fields = schema["properties"]["task"]["properties"]
        self.assertTrue(fields["distractors"]["uniqueItems"])
        self.assertEqual(fields["distractors"]["minItems"], 3)
        self.assertEqual(fields["distractors"]["maxItems"], 3)
        self.assertRegex("The measurements were _ to the millimetre.", fields["name"]["pattern"])
        self.assertRegex(self.question["name"], fields["name"]["pattern"])
        self.assertIsNone(re.fullmatch(fields["name"]["pattern"], "The measurements were ___ ."))

    async def test_instruction_only_old_choice_is_not_used_as_model_reference(self):
        client, context = _client_response("{}")
        original = self.original.model_copy(update={"name": "Fill in the missing word."})
        with patch("services.retry_tasks.generate.OllamaClient", return_value=context):
            await generate_retry_task(original, "English", [])
        self.assertNotIn(original.name, client.generate.await_args.args[0])

    async def test_semantic_review_checks_general_topics_and_propagates_reason(self):
        task = NewCorrectTask.model_validate({
            **self.question, "options": ["precise", "exact", "vast", "dull"],
        })
        client, context = _client_response(
            '{"reason":"Both precise and exact fit the question.",'
            '"solutions":["precise","exact"]}'
        )

        async def run_without_cache(kind, payload, *, parse, compute, dump):
            return await compute()

        with (
            patch("guardrails.semantic_validation.get_or_fill", side_effect=run_without_cache),
            patch("guardrails.semantic_validation.validate_answer_and_grammar"),
            patch("guardrails.semantic_validation.OllamaClient", return_value=context),
            self.assertRaisesRegex(OutputValidationError, "Both precise and exact"),
        ):
            await validate_retry_task_semantics(task, "English")
        self.assertNotIn("Proposed key:", client.generate.await_args.args[0])

    async def test_retry_uses_shape_and_semantic_feedback(self):
        bad_stem = {**self.question, "name": "Fill in the missing word."}
        ambiguous = {
            **self.question, "options": ["precise", "exact", "vast", "dull"],
        }
        with (
            patch(
                "services.retry_tasks.generate.generate_retry_task",
                side_effect=[self._raw_choice(task) for task in (
                    bad_stem, ambiguous, self.question,
                )],
            ) as generate,
            patch(
                "services.retry_tasks.generate.validate_retry_task_semantics",
                side_effect=[OutputValidationError("Two options fit"), None],
            ) as judge,
        ):
            result = await generate_validated_retry_task(self.original, "English", [])

        self.assertEqual(result.answer, "precise")
        self.assertCountEqual(result.options, self.question["options"])
        self.assertEqual(judge.await_count, 2)
        self.assertIn("standalone question", generate.await_args_list[1].kwargs["previous_error"])
        self.assertEqual(generate.await_args.kwargs["previous_error"], "Two options fit")

    async def test_uses_same_topic_fallback_after_rejected_model_output(self):
        with patch(
            "services.retry_tasks.generate.generate_retry_task", return_value="{}"
        ) as generate:
            result = await generate_validated_retry_task(self.original, "English", [])
        self.assertEqual(generate.await_count, 3)
        self.assertEqual(result.topic, self.original.topic)
        self.assertEqual(result.task_type, self.original.task_type)
        self.assertIn(result.answer, result.options)
        self.assertNotEqual(result.name, self.original.name)

    def test_fallbacks_cover_each_lesson_topic_and_prefer_unused_stems(self):
        for topic in ("Grammar", "Vocabulary"):
            for task_type in TaskType:
                with self.subTest(topic=topic, task_type=task_type):
                    original = self.original.model_copy(update={
                        "topic": topic, "task_type": task_type
                    })
                    first = fallback_retry_task(original, "English", set())
                    self.assertIsNotNone(first)
                    second = fallback_retry_task(original, "English", {first.name.casefold()})
                    self.assertIsNotNone(second)
                    self.assertNotEqual(first.name, second.name)
                    first_as_original = original.model_copy(update={"name": first.name})
                    self.assertEqual(
                        fallback_retry_task(first_as_original, "English", set()).name,
                        second.name,
                    )

    @staticmethod
    def _raw_choice(task):
        data = dict(task)
        data["distractors"] = [option for option in data.pop("options") if option != data["answer"]]
        return json.dumps({"task": data})


class EvaluationTests(unittest.TestCase):
    def test_exact_and_empty_answers_override_the_model(self):
        answers = (" IS  WATCHING ", "", "watches")
        request = TestResultsRequest(
            language="English", levels=["A1"], topics=["Grammar"],
            tasks_results=[
                {"name": "She _ TV right now.", "answer": "is watching",
                 "user_answer": answer, "topic": "Grammar"}
                for answer in answers
            ],
        )
        score = TaskEvaluationScore(
            vocabulary_score=0,
            tasks_scores=[
                {"topic": "Grammar", "is_correct": verdict}
                for verdict in (False, True, False)
            ],
        )
        result = _apply_certain_grades(score, request)
        self.assertEqual([task.is_correct for task in result.tasks_scores], [True, False, False])


if __name__ == "__main__":
    unittest.main()
