from guardrails.prompt_injection import security_rules, untrusted_field
from schemas.test_results import TestResultsRequest


def convert_test_results_to_prompt(request: TestResultsRequest) -> str:
    tasks_count = len(request.tasks_results)
    topics_str = ", ".join(request.topics)

    tasks_results_str = ""
    for i, task in enumerate(request.tasks_results, 1):
        tasks_results_str += f"\n{i}. task: {untrusted_field(task.name, 'task_name')}\n"
        tasks_results_str += f"   topic: {task.topic}\n"
        tasks_results_str += f"   correct answer: {untrusted_field(task.answer, 'correct_answer')}\n"
        tasks_results_str += f"   user answer: {untrusted_field(task.user_answer, 'user_answer')}\n"

    return f"""
        Check if each task in {request.language} is correct. Do not merge tasks.
        {security_rules()}

        Tasks, in order:
        {tasks_results_str}

        Allowed topic names: {topics_str}

        Grade each response against its own exercise and reference answer:
        - Missing answers and unrelated text are incorrect.
        - A matching answer is correct, ignoring case and extra spaces.
        - For true/false, only the matching verdict is correct.
        - An equivalent written form (such as doesn't / does not) is correct only
          if it preserves the meaning and the form actually being tested.
        - For a blank, test the answer in that exact position. It must satisfy the
          visible clues and the target grammar or vocabulary. A different tense,
          word, or meaning is not correct merely because the sentence reads well.

        tasks_scores: an array of exactly {tasks_count} objects, one per task, in the same order as the list above.
        Object number i belongs to task number i. Do not skip a task and do not add a task.
        Each object has:
        - topic: the topic of that task, copied exactly from the list
        - is_correct: true or false

        vocabulary_score: an integer from 0 to 100
        - evaluate vocabulary knowledge only
        - if the task tests a specific word, phrase, or meaning, check whether the user demonstrates knowledge of that particular vocabulary item

    """
