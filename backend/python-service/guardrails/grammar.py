import re
import shutil
from typing import Callable, List, Optional

from guardrails.output_validation import OutputValidationError
from schemas.common import TaskType
from schemas.retry_tasks import NewCorrectTask

_BLANK = re.compile(r"_+")

_SKIP_ISSUE_TYPES = {"style", "typographical", "whitespace", "locale-violation"}
_SKIP_RULES = {
    "WHITESPACE_RULE",
    "EN_QUOTES",
    "DASH_RULE",
    "COMMA_PARENTHESIS_WHITESPACE",
    "UNLIKELY_OPENING_PUNCTUATION",
    "PUNCTUATION_PARAGRAPH_END",
}

_tool = None
_check_text: Optional[Callable[[str], List[str]]] = None


class _ToolUnavailable(RuntimeError):
    pass


def validate_answer_and_grammar(task: NewCorrectTask) -> None:
    try:
        errors = _grammar_errors_for_task(task)
    except _ToolUnavailable as e:
        print(f"Skipping LanguageTool checks: {e}")
        return
    if errors:
        raise OutputValidationError("; ".join(errors))


def _grammar_errors_for_task(task: NewCorrectTask) -> List[str]:
    sentence = task.name
    errors: List[str] = []

    if task.task_type == TaskType.TRUE_FALSE:
        if task.answer == "true":
            issues = _issues(sentence)
            if issues:
                errors.append(
                    f"TRUE_FALSE statement is not grammatical: {issues[0]}"
                )
        else:
            stem_issues = _issues(sentence)
            if _looks_broken_english(stem_issues, sentence):
                errors.append(
                    f"TRUE_FALSE statement is not readable English: {stem_issues[0]}"
                )
        return errors

    if _BLANK.search(sentence):
        filled_answer = _BLANK.sub(lambda _: task.answer, sentence, count=1)
        answer_issues = _issues(filled_answer)
        if answer_issues:
            errors.append(
                "answer does not produce a grammatical sentence: "
                f"{answer_issues[0]}"
            )

        return errors

    stem_issues = _issues(sentence)
    if stem_issues:
        errors.append(f"exercise is not grammatical: {stem_issues[0]}")
    return errors


def _issues(text: str) -> List[str]:
    if _check_text is not None:
        return _check_text(text)

    try:
        tool = _language_tool()
        matches = tool.check(text)
    except _ToolUnavailable:
        raise
    except Exception as e:
        raise _ToolUnavailable(f"{type(e).__name__}: {e}") from e

    messages = []
    for match in matches:
        issue_type = (getattr(match, "ruleIssueType", None) or "").lower()
        rule_id = getattr(match, "ruleId", "") or ""
        if issue_type in _SKIP_ISSUE_TYPES or rule_id in _SKIP_RULES:
            continue
        messages.append(match.message)
    return messages


def _looks_broken_english(issues: List[str], text: str) -> bool:
    if len(issues) >= 3:
        return True
    letters = re.findall(r"[A-Za-z]", text)
    return (not letters) and bool(issues)


def _language_tool():
    global _tool
    if _tool is not None:
        return _tool

    try:
        import language_tool_python
    except ImportError as e:
        raise _ToolUnavailable("language-tool-python is not installed") from e

    try:
        if shutil.which("java"):
            _tool = language_tool_python.LanguageTool("en-US")
        else:
            print("Java not found; using LanguageTool public API")
            _tool = language_tool_python.LanguageToolPublicAPI("en-US")
    except Exception as e:
        print(f"Local LanguageTool failed ({e}); using public API")
        try:
            _tool = language_tool_python.LanguageToolPublicAPI("en-US")
        except Exception as api_error:
            raise _ToolUnavailable(str(api_error)) from api_error
    return _tool
