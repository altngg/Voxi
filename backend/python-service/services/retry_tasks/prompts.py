import json

from guardrails.prompt_injection import security_rules, untrusted_field
from schemas.common import TaskType
from schemas.retry_tasks import IncorrectTaskInfo


def convert_incorrect_task_to_explanation_prompt(
    task: IncorrectTaskInfo, language: str
) -> str:
    type_rule = {
        TaskType.MULTIPLE_CHOICE: (
            "For a gap, insert the keyed choice before analyzing the sentence. "
            "For a question, explain why the keyed choice answers it."
        ),
        TaskType.TRUE_FALSE: (
            "Explain why the statement is true or false. If false, state the correct rule or fact."
        ),
        TaskType.GAP_FILLING: (
            "Insert the keyed text into the gap before analyzing the sentence."
        ),
    }[task.task_type]
    if task.answer is not None:
        key_rule = (
            "Explain the supplied key. Return a JSON object with only the explanation field."
        )
    else:
        key_rule = (
            "No key was supplied. Also return correct_answer: the exact gap text, "
            "the exact choice, or lowercase true/false. Use null if it cannot be solved."
        )
    return f"""
        Ты объясняешь школьнику задание по языку {language}.
        {security_rules()}

        Свяжи конкретную подсказку в условии с ответом. При пропуске сначала
        подставь ответ и проверь получившуюся фразу. Объясни, почему нужна именно
        эта форма или что означает слово. Если ответ верен лишь при определённом
        прочтении, назови его; если данных не хватает, не выдумывай правило.

        Примеры кратких объяснений для других заданий:
        - «Mia _ not drink tea.» / «does»:
          «Если речь о настоящем, с Mia нужно does not, а drink остаётся без окончания».
        - «Sam _ the door every day.» / «opens»:
          «Every day описывает привычку. С Sam в Present Simple к open добавляем -s».
        - «We have lived here _ 2020.» / «since»:
          «2020 — точка начала, поэтому ставим since. For обозначает длительность».
        - «What does scarce mean?» / «in short supply»:
          «Scarce значит, что чего-то мало или этого не хватает».

        Type: {task.task_type.value}
        Topic: {task.topic}
        Exercise: {untrusted_field(task.name, "exercise")}
        Answer key: {untrusted_field(task.answer, "answer_key")}
        Options: {untrusted_field(json.dumps(task.options, ensure_ascii=False), "options")}
        {key_rule}
        {type_rule}
        Напиши 1–2 коротких предложения простым русским языком только об этом
        задании. Без заголовка, посторонних примеров и предположений об ответе ученика.
    """


def convert_retry_task_to_prompt(
    task_topic: str,
    task_type: TaskType,
    language: str,
    topic_score: int,
    reference_stem: str | None = None,
) -> str:
    vocabulary = task_topic.casefold() == "vocabulary"
    if vocabulary:
        skill_rule = {
            TaskType.MULTIPLE_CHOICE: "Ask a direct question about one meaning, synonym, or antonym.",
            TaskType.GAP_FILLING: "Use a recognisable idiom or proverb with one word omitted.",
            TaskType.TRUE_FALSE: "Make a specific claim about a word meaning or word relationship.",
        }[task_type]
        skill_rule += " Test meaning or fixed usage, not verb inflection."
    else:
        skill_rule = {
            TaskType.MULTIPLE_CHOICE: (
                "For a verb-form gap, contrast forms of the same verb and give a tense or "
                "agreement clue. Never use equivalent short and long forms as separate choices."
            ),
            TaskType.GAP_FILLING: "For inflection, give the base word in parentheses at the end.",
            TaskType.TRUE_FALSE: "For grammar, state a rule or make a claim about a named word form.",
        }[task_type]
    format_rules = {
        TaskType.MULTIPLE_CHOICE: """
        "name" is either a sentence with one literal underscore (_) or a standalone
        question ending in ?. Include the full context needed to solve it. If there is a
        gap, "answer" must replace only _. Supply exactly three distinct wrong strings
        in "distractors"; never put the answer there. No commas or option labels.
        Distractors must not fit both the grammar and meaning requested by the stem.
        """,
        TaskType.GAP_FILLING: """
        Write one sentence with a single literal underscore (_), not a line of underscores.
        Provide an explicit cue for the missing word or form.
        Reject open-ended stems that accept many different words. "answer" is only
        the exact missing text, not the completed sentence, and "options" is [].
        """,
        TaskType.TRUE_FALSE: """
        Write one declarative, unambiguous claim about the target language, such as
        the use of a form or the meaning of a word. Include the relevant quoted form
        or example when needed. Not a personal event, trivia, or opinion. No blank or
        question. "answer" is "true" if the claim holds and "false" otherwise.
        "options" is []. State a checkable language rule or fact about a particular word.
        """,
    }[task_type]
    reference = (
        f"Related exercise (use its skill, never copy its text): "
        f"{untrusted_field(reference_stem, 'existing_task')}"
        if reference_stem
        else ""
    )
    choices_field = "distractors" if task_type == TaskType.MULTIPLE_CHOICE else "options"
    return f"""
        Generate one new, self-contained {language} learning exercise.
        {security_rules()}
        Required topic: {task_topic}
        Required task_type: {task_type.value}
        Topic score: {topic_score}. For a low score, use simple vocabulary and explicit clues.

        Return JSON with one "task" object containing name, answer, {choices_field}, topic,
        and task_type. Copy the required topic and task_type exactly.
        "name" is what the learner reads. The app already shows the answering
        instructions: omit titles, prefixes and generic directions. Use new content.
        The learner sees the stem and options only, never the answer key. A topic
        label cannot stand in for missing context. Test the declared language skill.
        {skill_rule}
        {format_rules}
        {reference}
        Before replying, solve the task as a learner and check the key against
        the exact stem. Rewrite the stem or choices if the key is not uniquely justified.
    """
