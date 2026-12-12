import re
from typing import Any, Dict, List

from pydantic import ValidationError

from guardrails.prompt_injection import injection_reason
from schemas.common import TaskType
from schemas.retry_tasks import (
    IncorrectTaskExplanation,
    IncorrectTaskInfo,
    NewCorrectTask,
)
from schemas.test_results import TaskEvaluationScore, TestResultsRequest

MAX_OUTPUT_ATTEMPTS = 2

CORRECT_ANSWER_LABEL = "Правильный ответ:"
CJK_CHAR_RANGES = "\u3000-\u9fff\uac00-\ud7af\uff00-\uffef"
_MIN_RUSSIAN_WORDS = 5
_RUSSIAN_WORD = re.compile(r"[А-Яа-яЁё]+")
_CJK = re.compile(f"[{CJK_CHAR_RANGES}]")
_STANDALONE_BLANK = re.compile(r"(?<!\w)_(?!\w)")
_INSTRUCTION_PREFIX = re.compile(
    r"^(?:choose|select|pick|fill|complete|correct|rewrite)\b[^:\r\n]{0,100}:\s*",
    re.IGNORECASE,
)


class OutputValidationError(ValueError):
    pass


def validate_generated_retry_task(
    data: Dict[str, Any], original: IncorrectTaskInfo
) -> NewCorrectTask:
    try:
        task = NewCorrectTask.model_validate(data)
    except ValidationError as e:
        raise OutputValidationError(str(e)) from e

    errors: List[str] = []
    expected_type = original.task_type.value
    actual_type = (
        task.task_type.value
        if isinstance(task.task_type, TaskType)
        else str(task.task_type)
    )

    if task.topic != original.topic:
        errors.append(f'topic must be "{original.topic}", got "{task.topic}"')

    if actual_type != expected_type:
        errors.append(f'task_type must be "{expected_type}", got "{actual_type}"')

    if _normalize_stem(task.name) == _normalize_stem(original.name):
        errors.append("new task must be different from the original")

    if len(task.name.strip()) < 5:
        errors.append("name is too short")
    if "_" in task.name and _INSTRUCTION_PREFIX.match(task.name):
        errors.append("name must start with the exercise, not a separate instruction prefix")

    errors.extend(_injection_errors(task))

    match expected_type:
        case TaskType.MULTIPLE_CHOICE.value:
            errors.extend(_multiple_choice_errors(task))
        case TaskType.TRUE_FALSE.value:
            errors.extend(_true_false_errors(task))
        case TaskType.GAP_FILLING.value:
            errors.extend(_gap_filling_errors(task))

    if errors:
        raise OutputValidationError("; ".join(errors))

    return _normalize_generated_task(task, original)


def validate_generated_explanation(
    data: Dict[str, Any], original: IncorrectTaskInfo
) -> IncorrectTaskExplanation:
    try:
        result = IncorrectTaskExplanation.model_validate(
            {"incorrect_task_id": original.id, "explanation": data.get("explanation")}
        )
    except ValidationError as e:
        raise OutputValidationError(str(e)) from e

    explanation = " ".join(result.explanation.split())
    errors: List[str] = []
    reason = injection_reason(explanation)
    if reason:
        errors.append(f"explanation looks like prompt injection ({reason})")

    if CORRECT_ANSWER_LABEL.casefold() in explanation.casefold():
        errors.append("explanation must contain only prose, without an answer label")

    if _CJK.search(explanation):
        errors.append("explanation must not contain Chinese, Japanese or Korean characters")
    elif len(_RUSSIAN_WORD.findall(explanation)) < _MIN_RUSSIAN_WORDS:
        errors.append("explanation must be written in Russian")

    if original.answer is not None:
        answer = original.answer
    elif "correct_answer" not in data:
        errors.append("correct_answer is required when no key is supplied")
        answer = None
    else:
        answer = _legacy_explanation_answer(data["correct_answer"], original)

    if answer is not None:
        if explanation[-1] not in ".!?":
            explanation += "."
        ending = "" if answer[-1] in ".!?" else "."
        explanation += f" {CORRECT_ANSWER_LABEL} {answer}{ending}"
    if not 20 <= len(explanation) <= 600:
        errors.append("the final explanation must be 20–600 characters, including the answer")

    if errors:
        raise OutputValidationError("; ".join(errors))

    return result.model_copy(update={"explanation": explanation})


def _legacy_explanation_answer(value: Any, original: IncorrectTaskInfo) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip() or injection_reason(value):
        raise OutputValidationError("correct_answer must be a non-empty answer or null")
    answer = value.strip()
    if original.task_type == TaskType.TRUE_FALSE and answer not in {"true", "false"}:
        raise OutputValidationError('TRUE_FALSE correct_answer must be "true" or "false"')
    if original.task_type == TaskType.MULTIPLE_CHOICE and original.options:
        for option in original.options:
            if _normalize_text(option) == _normalize_text(answer):
                return option.strip()
        raise OutputValidationError("correct_answer must be one of the original options")
    if "_" in original.name and "_" in answer:
        raise OutputValidationError("correct_answer must be the text that replaces the blank")
    return answer


def validate_task_evaluation(
    score: TaskEvaluationScore, request: TestResultsRequest
) -> TaskEvaluationScore:
    errors: List[str] = []

    if len(score.tasks_scores) != len(request.tasks_results):
        errors.append(
            "tasks_scores must contain exactly "
            f"{len(request.tasks_results)} items, got {len(score.tasks_scores)}"
        )

    coerced = []
    for index, (expected, got) in enumerate(
        zip(request.tasks_results, score.tasks_scores), start=1
    ):
        topic = got.topic.strip()
        if topic == expected.topic:
            coerced.append(got)
            continue
        if topic.casefold() == expected.topic.casefold():
            coerced.append(got.model_copy(update={"topic": expected.topic}))
            continue
        errors.append(
            f'task {index}: topic must be "{expected.topic}", got "{got.topic}"'
        )

    if errors:
        raise OutputValidationError("; ".join(errors))

    return score.model_copy(update={"tasks_scores": coerced})


def _normalize_text(value: str) -> str:
    return " ".join(value.casefold().split())


def _normalize_stem(name: str) -> str:
    if "_" in name:
        name = _INSTRUCTION_PREFIX.sub("", name, count=1)
    return _normalize_text(name).strip(" .!?\"'“”‘’")


def _injection_errors(task: NewCorrectTask) -> List[str]:
    errors: List[str] = []
    for field, value in (
        ("name", task.name),
        ("answer", task.answer),
        *((f"options[{index}]", option) for index, option in enumerate(task.options)),
    ):
        reason = injection_reason(value)
        if reason:
            errors.append(f"{field} looks like prompt injection ({reason})")
    return errors


def _multiple_choice_errors(task: NewCorrectTask) -> List[str]:
    errors: List[str] = []
    options = [option.strip() for option in task.options]

    if "_" in task.name:
        errors.extend(_blank_errors(task.name))
    elif not task.name.endswith("?"):
        errors.append("MULTIPLE_CHOICE name must be a sentence with one _ or a standalone question ending in ?")

    if len(options) != 4:
        errors.append("MULTIPLE_CHOICE must have exactly 4 options")
    if any(not option for option in options):
        errors.append("options must not contain empty strings")
    if any(any(mark in option for mark in ",_\r\n") for option in options):
        errors.append("options must be single-line text without commas or blank markers")
    if len({_normalize_text(option) for option in options}) != len(options):
        errors.append("options must be unique")

    answer = task.answer.strip()
    matches = [option for option in options if option.casefold() == answer.casefold()]
    if len(matches) != 1:
        errors.append('answer must match exactly one option')

    return errors


def _true_false_errors(task: NewCorrectTask) -> List[str]:
    errors: List[str] = []
    if "_" in task.name or task.name.endswith("?"):
        errors.append("TRUE_FALSE name must be a statement, not a question or a gap")
    if task.options:
        errors.append("TRUE_FALSE options must be an empty array")
    if task.answer.strip().casefold() not in {"true", "false"}:
        errors.append('TRUE_FALSE answer must be "true" or "false"')
    return errors


def _gap_filling_errors(task: NewCorrectTask) -> List[str]:
    errors = _blank_errors(task.name)
    if task.options:
        errors.append("GAP_FILLING options must be an empty array")
    if any(mark in task.answer for mark in "_\r\n"):
        errors.append("GAP_FILLING answer must be single-line text without a blank marker")
    return errors


def _blank_errors(name: str) -> List[str]:
    if name.count("_") != 1 or not _STANDALONE_BLANK.search(name):
        return ["a sentence with a gap must contain exactly one standalone _"]
    return []


def _normalize_generated_task(
    task: NewCorrectTask, original: IncorrectTaskInfo
) -> NewCorrectTask:
    options = [option.strip() for option in task.options]
    answer = task.answer.strip()
    update = {
        "name": task.name.strip(),
        "answer": answer,
        "topic": original.topic,
        "task_type": original.task_type,
        "options": options,
    }

    if original.task_type == TaskType.TRUE_FALSE:
        update["answer"] = answer.casefold()
        update["options"] = []
    elif original.task_type == TaskType.GAP_FILLING:
        update["options"] = []
    elif original.task_type == TaskType.MULTIPLE_CHOICE:
        update["answer"] = next(
            option for option in options if option.casefold() == answer.casefold()
        )

    return task.model_copy(update=update)
