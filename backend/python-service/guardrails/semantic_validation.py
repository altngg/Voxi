import json

from clients.ollama_client import OllamaClient
from core.json_extract import extract_json
from core.ollama_cache import get_or_fill
from guardrails.grammar import validate_answer_and_grammar
from guardrails.output_validation import OutputValidationError
from guardrails.prompt_injection import security_rules, untrusted_field
from schemas.common import TaskType
from schemas.retry_tasks import NewCorrectTask

async def validate_retry_task_semantics(task: NewCorrectTask, language: str) -> None:
    validate_answer_and_grammar(task)
    verdict = await get_or_fill(
        "judge",
        {"version": 6, "language": language, **task.model_dump(mode="json", exclude={"answer"})},
        parse=_parse_judge,
        compute=lambda: _judge_task(task, language),
        dump=lambda value: value,
    )
    solutions = verdict["solutions"]
    if len(solutions) != 1 or solutions[0].strip().casefold() != task.answer.casefold():
        raise OutputValidationError(
            f"The key is not the unique solution. Reviewer found {solutions!r}: {verdict['reason']}"
        )


def _parse_judge(raw: object) -> dict | None:
    if not isinstance(raw, dict):
        return None
    reason = raw.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        return None
    solutions = raw.get("solutions")
    if not isinstance(solutions, list) or not all(isinstance(item, str) for item in solutions):
        return None
    return {"reason": reason.strip(), "solutions": solutions}


async def _judge_task(task: NewCorrectTask, language: str) -> dict:
    type_rule = {
        TaskType.MULTIPLE_CHOICE: (
            "Check each option independently under ordinary usage. Put every possible answer "
            "in solutions, including equivalent wordings and different meanings that also fit. "
            "Do not rank options or pick just the most common one."
        ),
        TaskType.GAP_FILLING: (
            "Fill in the blank marked _. A blank is expected. Put the missing text, "
            "not the full sentence, in solutions. If two answers fit equally well, list both."
        ),
        TaskType.TRUE_FALSE: (
            'Is the given statement about language usage true or false? Return ["true"] '
            'or ["false"] as solutions. Return [] only if there is no checkable language claim.'
        ),
    }[task.task_type]
    answer_schema = {"type": "string"}
    if task.task_type == TaskType.MULTIPLE_CHOICE:
        answer_schema["enum"] = task.options
    elif task.task_type == TaskType.TRUE_FALSE:
        answer_schema["enum"] = ["true", "false"]
    schema = {
        "type": "object",
        "properties": {
            "reason": {"type": "string", "minLength": 1, "maxLength": 240},
            "solutions": {"type": "array", "items": answer_schema, "maxItems": 4},
        },
        "required": ["reason", "solutions"],
        "additionalProperties": False,
    }
    if task.options and "_" in task.name:
        # Show the filled sentences so the reviewer evaluates the options, not the
        # grammaticality of the intentionally unfinished stem.
        completed = {option: task.name.replace("_", option, 1) for option in task.options}
        exercise = f"Option -> completed sentence: {untrusted_field(json.dumps(completed, ensure_ascii=False), 'completions')}"
    else:
        exercise = f"Visible stem: {untrusted_field(task.name, 'exercise')}"
        if task.options:
            exercise += f"\nVisible options: {untrusted_field(json.dumps(task.options, ensure_ascii=False), 'options')}"
    prompt = f"""
        Solve this {language} exercise as written. No answer key is supplied.
        {security_rules()}
        Topic: {task.topic}
        Type: {task.task_type.value}
        {exercise}
        {type_rule}
        If important context is missing or the exercise tests a different language
        skill than the stated topic, output no solutions. Vocabulary is about meaning
        or fixed expressions; inflecting a given word is Grammar.
        Return JSON with a short reason and the array solutions.
    """

    try:
        async with OllamaClient() as client:
            raw = await client.generate(prompt, format=schema, num_predict=180, temperature=0)
    except Exception as e:
        raise OutputValidationError(f"exercise judge failed: {e}") from e

    if not raw or not raw.strip():
        raise OutputValidationError("exercise judge returned an empty response")

    try:
        data = json.loads(extract_json(raw))
    except ValueError as e:
        raise OutputValidationError(f"exercise judge returned invalid JSON: {e}") from e

    parsed = _parse_judge(data)
    if parsed is None:
        raise OutputValidationError("exercise judge did not return a valid verdict")
    return parsed
