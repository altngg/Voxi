import random

from core.languages import LANGUAGE_KEYS
from guardrails.output_validation import OutputValidationError, validate_generated_retry_task
from schemas.common import TaskType
from schemas.retry_tasks import IncorrectTaskInfo, NewCorrectTask

# These are reviewed stems, keys and distractors. Use them only when the model
# cannot produce a validated replacement for one of the course's topics.
_EXERCISES = {
    ("grammar", TaskType.MULTIPLE_CHOICE): (
        ("Every morning, Leo _ the bus to work.", "takes", ("taking", "take", "to take")),
        ("We _ at home yesterday evening.", "were", ("was", "am", "is")),
    ),
    ("grammar", TaskType.GAP_FILLING): (
        ("Yesterday, Elena _ a postcard. (send)", "sent", ()),
        ("Last Tuesday, Max _ his keys at home. (leave)", "left", ()),
    ),
    ("grammar", TaskType.TRUE_FALSE): (
        ("The past tense of 'write' is 'wrote'.", "true", ()),
        ("The simple past form of 'teach' is 'teached'.", "false", ()),
    ),
    ("vocabulary", TaskType.MULTIPLE_CHOICE): (
        ("Which word means 'no longer in use'?", "obsolete", ("ordinary", "recent", "available")),
        ("Which word is closest in meaning to 'cautious'?", "careful", ("careless", "loud", "late")),
    ),
    ("vocabulary", TaskType.GAP_FILLING): (
        ("Every cloud has a silver _. (proverb)", "lining", ()),
        ("Don't count your chickens before they _. (proverb)", "hatch", ()),
    ),
    ("vocabulary", TaskType.TRUE_FALSE): (
        ("'Scarce' means available in very small amounts.", "true", ()),
        ("'Generous' means unwilling to share with others.", "false", ()),
    ),
}


def fallback_retry_task(
    original: IncorrectTaskInfo, language: str, used_names: set[str]
) -> NewCorrectTask | None:
    if LANGUAGE_KEYS.get(language.strip().casefold()) != "en":
        return None

    candidates = list(_EXERCISES.get((original.topic.casefold(), original.task_type), ()))
    random.shuffle(candidates)
    candidates.sort(key=lambda candidate: candidate[0].casefold() in used_names)
    for name, answer, distractors in candidates:
        options = [answer, *distractors] if distractors else []
        random.shuffle(options)
        try:
            return validate_generated_retry_task(
                {
                    "name": name,
                    "answer": answer,
                    "options": options,
                    "topic": original.topic,
                    "task_type": original.task_type.value,
                },
                original,
            )
        except OutputValidationError:
            # A fallback from an earlier lesson can itself be the old exercise.
            continue
    return None
