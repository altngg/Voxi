from typing import Optional
import json
import re

from fastapi import HTTPException

from clients.ollama_client import OllamaClient
from core.json_extract import extract_json
from core.ollama_cache import get_or_fill
from guardrails.output_validation import (
    CJK_CHAR_RANGES,
    MAX_OUTPUT_ATTEMPTS,
    OutputValidationError,
    validate_generated_explanation,
)
from guardrails.prompt_injection import injection_reason, quote_data
from schemas.common import TaskType
from schemas.retry_tasks import IncorrectTaskExplanation, IncorrectTaskInfo
from services.retry_tasks.prompts import convert_incorrect_task_to_explanation_prompt

_EXPLANATION_NUM_PREDICT = 180
_INSTRUCTION_VERB = re.compile(r"^(?:choose|select|pick|identify|fill|complete|correct|rewrite)\b", re.I)
_CONTEXT_REFERENCE = re.compile(
    r"\b(?:the|this|following|above|below)\s+(?:sentence|passage|text|dialogue|example)\b",
    re.I,
)

_EXPLANATION_SCHEMA = {
    "type": "object",
    "properties": {
        "explanation": {
            "type": "string",
            "minLength": 20,
            "maxLength": 300,
            "pattern": f"^[^{CJK_CHAR_RANGES}]+$",
        },
    },
    "required": ["explanation"],
    "additionalProperties": False,
}

_UNKEYED_EXPLANATION_SCHEMA = {
    **_EXPLANATION_SCHEMA,
    "properties": {
        **_EXPLANATION_SCHEMA["properties"],
        "correct_answer": {
            "anyOf": [{"type": "string", "minLength": 1, "maxLength": 200}, {"type": "null"}]
        },
    },
    "required": ["explanation", "correct_answer"],
}

_INJECTED_TASK_EXPLANATION = (
    "Ответ должен содержать только решение задания. "
    "В этом ответе есть посторонний текст, поэтому он не засчитан."
)


def _explanation_cache_payload(task: IncorrectTaskInfo, language: str) -> dict:
    return {
        "language": language,
        "name": task.name,
        "topic": task.topic,
        "task_type": task.task_type.value,
        "answer": task.answer,
        "options": task.options,
        "explanation_prompt": 5,
    }


def _parse_explanation(raw: object, task_id: int) -> IncorrectTaskExplanation | None:
    if not isinstance(raw, dict) or not isinstance(raw.get("explanation"), str):
        return None
    try:
        return IncorrectTaskExplanation(
            incorrect_task_id=task_id, explanation=raw["explanation"]
        )
    except Exception:
        return None


async def generate_validated_explanation(
    task: IncorrectTaskInfo, language: str
) -> IncorrectTaskExplanation:
    if injection_reason(task.name):
        return IncorrectTaskExplanation(
            incorrect_task_id=task.id, explanation=_INJECTED_TASK_EXPLANATION
        )
    if _has_missing_referenced_context(task):
        explanation = (
            "В условии есть только инструкция, но нет текста, на который она ссылается. "
            "Поэтому из условия нельзя определить ответ."
        )
        return validate_generated_explanation(
            {"explanation": explanation, "correct_answer": None}, task
        )

    return await get_or_fill(
        "explanation",
        _explanation_cache_payload(task, language),
        parse=lambda raw: _parse_explanation(raw, task.id),
        compute=lambda: _generate_validated_explanation_uncached(task, language),
        dump=lambda result: {"explanation": result.explanation},
    )


def _has_missing_referenced_context(task: IncorrectTaskInfo) -> bool:
    stem = task.name
    return (
        task.task_type == TaskType.MULTIPLE_CHOICE
        and bool(_INSTRUCTION_VERB.search(stem) and _CONTEXT_REFERENCE.search(stem))
        and not any(mark in stem for mark in "_:'\"‘’“”\r\n")
        and not re.search(r"[.!?]\s+\S", stem)
        and not any(re.search(r"\s", option.strip()) for option in task.options)
    )


async def _generate_validated_explanation_uncached(
    task: IncorrectTaskInfo, language: str
) -> IncorrectTaskExplanation:
    last_error = None
    last_raw = None

    for _ in range(MAX_OUTPUT_ATTEMPTS):
        try:
            raw_response = await generate_explanation(
                task, language, previous_error=last_error
            )
            last_raw = raw_response
            data = json.loads(extract_json(raw_response))
            if not isinstance(data, dict):
                raise OutputValidationError("response must be a JSON object")
            return validate_generated_explanation(data, task)
        except HTTPException:
            raise
        except (json.JSONDecodeError, OutputValidationError) as e:
            last_error = str(e)
            print(
                f"Output validation error for explanation of task {task.id}: {e}\n"
                f"Raw response: {last_raw}"
            )

    raise HTTPException(
        status_code=500,
        detail=f"Invalid explanation for task {task.id}: {last_error}. Raw response: {last_raw}",
    )


async def generate_explanation(
    task: IncorrectTaskInfo,
    language: str,
    previous_error: Optional[str] = None,
) -> str:
    prompt = convert_incorrect_task_to_explanation_prompt(task, language)
    schema = _EXPLANATION_SCHEMA if task.answer is not None else _UNKEYED_EXPLANATION_SCHEMA
    if previous_error:
        prompt += f"""

        The previous result failed these checks:
        {quote_data(previous_error, "validation_error")}
        Rewrite the explanation to pass the checks. Keep it tied to the exercise.
        """

    try:
        async with OllamaClient() as client:
            raw_response = await client.generate(
                prompt,
                format=schema,
                num_predict=_EXPLANATION_NUM_PREDICT,
                temperature=0.25,
            )
    except Exception as e:
        print(f"Error details: {type(e).__name__}: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

    if not raw_response or not raw_response.strip():
        raise OutputValidationError("Empty response from Ollama")

    return raw_response
