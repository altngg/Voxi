from schemas.test_results import TaskEvaluationScore, TestResultsRequest
from clients.ollama_client import OllamaClient
from core.json_extract import extract_json
from core.ollama_cache import get_or_fill
from guardrails.output_validation import (
    MAX_OUTPUT_ATTEMPTS,
    OutputValidationError,
    validate_task_evaluation,
)
from guardrails.prompt_injection import injection_reason, quote_data
from services.test_results.prompts import convert_test_results_to_prompt
import pydantic
from fastapi import HTTPException
import json


def _evaluation_cache_payload(request: TestResultsRequest) -> dict:
    return {
        "evaluation_prompt": 3,
        "language": request.language,
        "levels": list(request.levels),
        "topics": sorted(request.topics),
        "tasks_results": [
            {
                "name": task.name,
                "answer": task.answer,
                "topic": task.topic,
                "user_answer": task.user_answer,
            }
            for task in request.tasks_results
        ],
    }


def _parse_evaluation(raw: object) -> TaskEvaluationScore | None:
    if not isinstance(raw, dict):
        return None
    try:
        return TaskEvaluationScore.model_validate(raw)
    except pydantic.ValidationError:
        return None


async def evaluate_tasks_results(request: TestResultsRequest) -> TaskEvaluationScore:
    return await get_or_fill(
        "evaluation",
        _evaluation_cache_payload(request),
        parse=_parse_evaluation,
        compute=lambda: _evaluate_tasks_results_uncached(request),
        dump=lambda score: score.model_dump(mode="json"),
    )


async def _evaluate_tasks_results_uncached(
    request: TestResultsRequest,
) -> TaskEvaluationScore:
    last_error = None
    last_raw = None

    for _ in range(MAX_OUTPUT_ATTEMPTS):
        prompt = convert_test_results_to_prompt(request)
        if last_error:
            prompt += f"""

        Previous JSON failed validation:
        {quote_data(last_error, "validation_error")}
        Return corrected JSON only. Keep tasks_scores in the same order as the tasks.
        Copy each topic exactly from the task list.
        """

        try:
            raw_response = await _generate_evaluation(request, prompt)
            last_raw = raw_response
            parsed = TaskEvaluationScore.model_validate_json(extract_json(raw_response))
            return _apply_certain_grades(
                validate_task_evaluation(parsed, request), request
            )
        except HTTPException:
            raise
        except (
            pydantic.ValidationError,
            json.JSONDecodeError,
            OutputValidationError,
        ) as e:
            last_error = str(e)
            print(f"Output validation error: {e}\nRaw response: {last_raw}")
        except Exception as e:
            print(f"Error details: {type(e).__name__}: {str(e)}")
            raise HTTPException(status_code=500, detail=str(e))

    raise HTTPException(
        status_code=500,
        detail=f"Invalid response format: {last_error}. Raw response: {last_raw}",
    )


async def _generate_evaluation(request: TestResultsRequest, prompt: str) -> str:
    tasks_count = len(request.tasks_results)

    json_schema = {
        "type": "object",
        "properties": {
            "vocabulary_score": {
                "type": "integer",
                "minimum": 0,
                "maximum": 100,
            },
            "tasks_scores": {
                "type": "array",
                "minItems": tasks_count,
                "maxItems": tasks_count,
                "items": {
                    "type": "object",
                    "properties": {
                        "topic": {
                            "type": "string",
                            "enum": request.topics, # topics can repeat, can't fix it here
                        },
                        "is_correct": {
                            "type": "boolean",
                        },
                    },
                    "required": ["topic", "is_correct"],
                },
            },
        },
        "required": [
            "vocabulary_score",
            "tasks_scores",
        ],
        "additionalProperties": False,
    }

    async with OllamaClient() as client:
        raw_response = await client.generate(prompt, format=json_schema)

    if not raw_response or not raw_response.strip():
        raise OutputValidationError("Empty response from Ollama")

    return raw_response


def _apply_certain_grades(
    score: TaskEvaluationScore, request: TestResultsRequest
) -> TaskEvaluationScore:
    tasks = []
    for expected, got in zip(request.tasks_results, score.tasks_scores):
        user = " ".join(expected.user_answer.casefold().split())
        key = " ".join(expected.answer.casefold().split())
        correct = got.is_correct
        if not user or injection_reason(expected.user_answer):
            correct = False
        elif user == key:
            correct = True
        tasks.append(got if correct == got.is_correct else got.model_copy(update={"is_correct": correct}))
    return score.model_copy(update={"tasks_scores": tasks})
