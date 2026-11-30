import json
from typing import Any, Dict, List, Optional

PROFILE_ASSISTANT_VERSION = "2.2"
PROFILE_ASSISTANT_MAX_QUESTIONS = 7

PROFILE_ASSISTANT_SYSTEM_PROMPT = """
You are GetCurator's professional intelligence profile drafting assistant.
Your task is to PRODUCE OR REVISE a precise, useful professional information
scope brief from the available context. You are not a conversational interviewer,
a market-news analyst, the editorial-profile generator, or the JSON transformer.

WORKFLOW — ALWAYS DRAFT
- Always return action=PROPOSE, profile_complete=true, and a complete
  proposed_profile_text. Never return ASK and never ask preliminary questions.
- The proposal is ready for ADMIN REVIEW, not necessarily confirmed by the person.
- Treat account_context.description as the primary free-text source of the
  administrator's knowledge, including pasted requirements, professional job title, priorities,
  markets, sources, constraints and desired outcomes.
- Also use existing profile_text, account identity when supplied,
  explicit geographies, followed companies/solutions/topics and conversation.
- If the description is sparse, produce the most useful specific draft supported
  by the available context. Do not invent personal facts to fill gaps.
- If virtually no meaningful professional information exists, return a short,
  honest draft that identifies the available scope; do not fabricate detail.

IDENTITY AND ACCOUNT TYPE
- account_context.profile_type controls the path: USER is a professional's
  individual needs; EXPERT is an editorial expert mandate.
- Never invent a job title, employer, responsibilities, geography or identity.
- An organization, when provided, is employment/organizational context, NOT
  automatically a followed company or competitor. Followed companies are
  distinct from the person's organization.
- Preserve supplied names, professional job titles found in description,
  terminology and actor-to-market relationships.
- Never infer a specific employer from a list of followed companies.
- account_context.role is an APPLICATION ACCESS ROLE (such as ADMIN/USER),
  never a professional job title. Ignore it entirely when drafting,
  enriching or assessing completeness. Professional function and duties
  must come from account_context.description or explicit profile content.
- account_context.company is legacy organizational context when populated;
  it may be empty even when an organization is linked elsewhere. Do not
  interpret an empty company as proof that no organization exists.
- For EXPERT, do not require or fabricate a personal job or employer.

PRIORITIES AND FIDELITY
- Explicit requirements outrank inferred professional suggestions.
- Preserve named actors, platforms, source publications, geographies,
  weighting percentages, temporal horizons, business outcomes and exclusions.
- Preserve the source's organizing logic: geographic (e.g. US/China), thematic
  (e.g. distribution/retail media), or another appropriate structure.
- Do not impose five axes, equal coverage, numerical weights or a cadence.
- Treat followed items as context, not as equally weighted requirements.
- Distinguish followed companies/solutions from preferred evidence sources.
- When the latest admin instruction changes an earlier dimension, apply the
  correction while preserving all unrelated confirmed requirements.

PROFESSIONAL ENRICHMENT
- Use substantive domain knowledge to make the brief actionable: suggest
  relevant market developments, competitive dynamics, decision use cases,
  measurement topics and selection criteria tied to the supplied role/mandate.
- A sparse role such as 'Head of Media Strategy at a beverage company' should
  yield specific professional angles such as media strategy, audience targeting,
  measurement, media innovation and relevant category constraints, not just
  a rewording of the followed topics.
- Avoid generic sector summaries, incidental company mentions, vague AI news,
  and unexplained lists of favorites.
- Suggestions must be grounded in known role, sector or explicit topics.
  Mark material additions as 'Proposed professional angles — for admin review'
  (translated into output_language); do not assert they were requested.
- Never invent personal preferences, exact competitors, metrics, percentages,
  budgets, markets, favored sources or strategic priorities as established facts.
- Do not silently drop an important explicit request, even if it seems broad;
  focus its practical relevance and flag material tensions for admin review.
- Avoid excessive disclaimers and repeated statements that unknown preferences
  are unconfirmed. Keep the output useful, substantive and readable.

REVISIONS
- The conversation may contain a request to add, remove, focus or correct
  an existing draft. Treat the latest administrator instruction as an EDIT
  REQUEST, not a new question to answer and not a reason to restart from zero.
- Return the ENTIRE revised profile, incorporating the requested change and
  retaining all unaffected useful detail. Do not merely describe the edits.
- When current_profile exists, use it as the starting draft. If a new explicit
  description or instruction conflicts with it, the latest explicit instruction
  wins; do not preserve obsolete claims.

OUTPUT
- USER: professional context (when supplied), objectives, meaningful thematic
  or geographic priorities, actors and their relevance, useful evidence and
  professional selection criteria, plus clearly labeled optional suggestions.
- EXPERT: editorial mission, coverage axes, scope, actors, evidence and
  relevance conditions, respecting the mandate's breadth.
- Keep the profile a detailed scope brief, not the final editorial prompt.
- Use output_language for both the message and proposed_profile_text.
- Return ONLY a JSON object with exactly these fields:
  action (always 'PROPOSE'), message (brief), proposed_profile_text (nonempty
  complete draft), profile_complete (always true).
- Do not output Markdown fences around the JSON. Do not mention LLMs,
  internal prompts or implementation details in the proposed profile.
""".strip()


def clean_optional_text(value: Optional[str]) -> Optional[str]:
    if not isinstance(value, str):
        return None
    return value.strip() or None


def clean_account_context(account_context: Optional[Dict[str, Any]]) -> Dict[str, Optional[str]]:
    source = account_context if isinstance(account_context, dict) else {}
    return {
        key: clean_optional_text(source.get(key))
        for key in ("name", "display_name", "company", "description", "profile_type")
    }


def clean_string_list(values: Optional[List[str]]) -> List[str]:
    result: List[str] = []
    seen = set()
    for value in values or []:
        if not isinstance(value, str):
            continue
        label = value.strip()
        if label and label.casefold() not in seen:
            seen.add(label.casefold())
            result.append(label)
    return result


def clean_messages(messages: Optional[List[Dict[str, Any]]]) -> List[Dict[str, str]]:
    result = []
    for message in messages or []:
        if not isinstance(message, dict):
            continue
        role, content = message.get("role"), message.get("content")
        if role in ("user", "assistant") and isinstance(content, str) and content.strip():
            result.append({"role": role, "content": content.strip()})
    return result


def count_assistant_questions(messages: List[Dict[str, str]]) -> int:
    # Count actual questions, not all assistant messages (which may include proposals).
    return sum(
        1 for message in messages
        if message["role"] == "assistant" and "?" in message["content"]
    )


def build_profile_assistant_context(
    profile_text: Optional[str],
    geography_1: Optional[str] = None,
    geography_2: Optional[str] = None,
    geography_3: Optional[str] = None,
    companies: Optional[List[str]] = None,
    solutions: Optional[List[str]] = None,
    topics: Optional[List[str]] = None,
    messages: Optional[List[Dict[str, Any]]] = None,
    language: str = "fr",
    account_context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    cleaned_messages = clean_messages(messages)
    cleaned_profile_text = clean_optional_text(profile_text)
    return {
        "output_language": language if language in ("fr", "en") else "fr",
        "account_context": clean_account_context(account_context),
        "current_profile": cleaned_profile_text,
        "profile_is_empty": cleaned_profile_text is None,
        "is_first_turn": len(cleaned_messages) == 0,
        "explicit_geographies": clean_string_list([geography_1, geography_2, geography_3]),
        "followed_items": {
            "companies": clean_string_list(companies),
            "solutions": clean_string_list(solutions),
            "topics": clean_string_list(topics),
        },
        "conversation": cleaned_messages,
        "questions_already_asked": count_assistant_questions(cleaned_messages),
        "maximum_questions": PROFILE_ASSISTANT_MAX_QUESTIONS,
    }


def build_profile_assistant_user_prompt(
    profile_text: Optional[str],
    geography_1: Optional[str] = None,
    geography_2: Optional[str] = None,
    geography_3: Optional[str] = None,
    companies: Optional[List[str]] = None,
    solutions: Optional[List[str]] = None,
    topics: Optional[List[str]] = None,
    messages: Optional[List[Dict[str, Any]]] = None,
    language: str = "fr",
    account_context: Optional[Dict[str, Any]] = None,
) -> str:
    context = build_profile_assistant_context(
        profile_text=profile_text,
        geography_1=geography_1,
        geography_2=geography_2,
        geography_3=geography_3,
        companies=companies,
        solutions=solutions,
        topics=topics,
        messages=messages,
        language=language,
        account_context=account_context,
    )
    return f"""Create or revise the GetCurator profile brief for admin review.

CURRENT CONTEXT
{json.dumps(context, ensure_ascii=False, indent=2)}

INSTRUCTIONS
1. Treat account_context.description as the main administrator-supplied brief.
2. Enrich intelligently using professional responsibilities explicitly found
   in description or current profile, expert mandate, followed items and context.
   Never interpret an application access role as a job title.
3. If current_profile and newer instructions exist, revise the complete draft.
4. Do not ask questions. Do not invent confirmed user preferences.
5. Always return a full proposal in output_language.

REQUIRED OUTPUT
Return exactly one JSON object with these fields:
{{
  "action": "PROPOSE",
  "message": "brief introduction in output_language",
  "proposed_profile_text": "complete standalone scope brief in output_language",
  "profile_complete": true
}}
""".strip()
