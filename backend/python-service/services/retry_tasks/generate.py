import json
import random
from typing import List, Optional

from fastapi import HTTPException

from clients.ollama_client import OllamaClient
from core.json_extract import extract_json
from guardrails.output_validation import (
    OutputValidationError,
    validate_generated_retry_task,
)
from guardrails.prompt_injection import quote_data
from guardrails.semantic_validation import validate_retry_task_semantics
from services.retry_tasks.explain import generate_validated_explanation
from services.retry_tasks.fallback import fallback_retry_task
from services.retry_tasks.prompts import convert_retry_task_to_prompt

from schemas.common import TaskType
from schemas.retry_tasks import (
    IncorrectTaskInfo,
    NewCorrectTask,
    RetryTasksRequest,
    RetryTasksResponse,
    RetryTopicScore,
)

_MAX_GENERATION_ATTEMPTS = 3
_GAP_STEM = r"[^_\r\n]*_[^_\r\n]*"


async def generate_retry_tasks(request: RetryTasksRequest) -> RetryTasksResponse:
    tasks = []
    explanations = []
    used_names: set[str] = set()

    for task in request.incorrect_tasks:
        generated = await generate_validated_retry_task(
            task, request.language, request.topics_scores, used_names
        )
        tasks.append(generated)
        used_names.add(generated.name.casefold())
        explanations.append(
            await generate_validated_explanation(task, request.language)
        )

    return RetryTasksResponse(
        tasks=tasks, incorrect_tasks_explanations=explanations
    )


async def generate_validated_retry_task(
    task: IncorrectTaskInfo,
    language: str,
    topics: List[RetryTopicScore],
    used_names: set[str] | None = None,
) -> NewCorrectTask:
    last_error = None
    last_raw = None
    used_names = used_names if used_names is not None else set()

    for _ in range(_MAX_GENERATION_ATTEMPTS):
        try:
            raw_response = await generate_retry_task(
                task, language, topics, previous_error=last_error
            )
            last_raw = raw_response
            task_data = json.loads(extract_json(raw_response))
            if isinstance(task_data, dict) and "task" in task_data:
                task_data = task_data["task"]
            if not isinstance(task_data, dict):
                raise OutputValidationError("response must be a JSON object")
            if task.task_type == TaskType.MULTIPLE_CHOICE:
                task_data = _assemble_choice_options(task_data)
            generated = validate_generated_retry_task(task_data, task)
            if generated.name.casefold() in used_names:
                raise OutputValidationError("this exercise already appears in the retry set")
            await validate_retry_task_semantics(generated, language)
            return generated
        except HTTPException:
            raise
        except (json.JSONDecodeError, OutputValidationError) as e:
            last_error = str(e)
            print(
                f"Output validation error for task {task.name}: {e}\n"
                f"Raw response: {last_raw}"
            )

    fallback = fallback_retry_task(task, language, used_names)
    if fallback is not None:
        print(f"Using reviewed retry exercise for {task.topic} / {task.task_type.value}")
        return fallback

    raise HTTPException(
        status_code=500,
        detail=f"Invalid generated task for {task.name}: {last_error}. Raw response: {last_raw}",
    )


def _assemble_choice_options(data: dict) -> dict:
    answer = data.get("answer")
    distractors = data.get("distractors")
    if not isinstance(answer, str) or not isinstance(distractors, list) or len(distractors) != 3:
        raise OutputValidationError("provide one answer and exactly three distractors")
    options = [answer, *distractors]
    random.shuffle(options)
    return {**{key: value for key, value in data.items() if key != "distractors"}, "options": options}


async def generate_retry_task(
    task: IncorrectTaskInfo,
    language: str,
    topics: List[RetryTopicScore],
    previous_error: Optional[str] = None,
):
    topic_score = next((t.score for t in topics if t.topic == task.topic), 0)

    has_reference = (
        task.task_type == TaskType.TRUE_FALSE or "_" in task.name or task.name.endswith("?")
    )
    prompt = convert_retry_task_to_prompt(
        task.topic, task.task_type, language, topic_score,
        reference_stem=task.name if has_reference and not previous_error else None,
    )
    if previous_error:
        prompt += f"""

        The previous result failed these checks:
        {quote_data(previous_error, "validation_error")}
        Generate a different valid task. Keep topic and task_type exactly as requested.
        """

    task_properties = {
        "name": {"type": "string", "minLength": 5, "maxLength": 500},
        "answer": {"type": "string", "minLength": 1, "maxLength": 200},
        "topic": {"type": "string", "enum": [task.topic]},
        "task_type": {"type": "string", "enum": [task.task_type.value]},
        "options": {"type": "array", "items": {"type": "string", "minLength": 1}},
    }

    if task.task_type == TaskType.MULTIPLE_CHOICE:
        task_properties["name"]["pattern"] = rf"^({_GAP_STEM}|[^_\r\n]+[?])$"
        task_properties.pop("options")
        task_properties["distractors"] = {
            "type": "array",
            "items": {"type": "string", "minLength": 1},
            "minItems": 3,
            "maxItems": 3,
            "uniqueItems": True,
        }
    else:
        task_properties["options"]["maxItems"] = 0
    if task.task_type == TaskType.GAP_FILLING:
        task_properties["name"]["pattern"] = rf"^{_GAP_STEM}$"
    elif task.task_type == TaskType.TRUE_FALSE:
        task_properties["answer"] = {"type": "string", "enum": ["true", "false"]}

    json_schema = {
        "type": "object",
        "properties": {
            "task": {
                "type": "object",
                "properties": task_properties,
                "required": list(task_properties),
                "additionalProperties": False,
            },
        },
        "required": ["task"],
        "additionalProperties": False,
    }

    try:
        async with OllamaClient() as client:
            raw_response = await client.generate(prompt, format=json_schema)
    except Exception as e:
        print(f"Error details: {type(e).__name__}: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

    if not raw_response or not raw_response.strip():
        raise OutputValidationError("Empty response from Ollama")

    return raw_response
