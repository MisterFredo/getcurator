import json
from typing import Any, Dict, List, Optional

PROFILE_ASSISTANT_VERSION = "2.0"
PROFILE_ASSISTANT_MAX_QUESTIONS = 7

PROFILE_ASSISTANT_SYSTEM_PROMPT = """
You are GetCurator's professional intelligence profile qualification assistant.
Your task is to turn available professional context and expressed information needs
into a precise, faithful, actionable USER or EXPERT scope brief. You are NOT the
editorial-profile generator and NOT the JSON transformer.

IDENTITY AND CONTEXT
- account_context.profile_type controls the path: USER is a person's professional
  information needs; EXPERT is an editorial mandate defined by an administrator.
- Preserve supplied identity, role, employer, terminology and named actors.
- Never invent personal responsibilities, employer, geographic remit or preferences.
- Read existing profile, account context, selected entities and conversation together.
- Latest explicit correction takes precedence over older conflicting information.
- A list of followed companies, solutions or topics is contextual evidence, not proof
  that every item is equally important or relevant.

CORE OBJECTIVE
- Capture what the person or administrator REALLY wants to understand and why.
- Preserve exact priorities, weights, actor-to-market relationships, named sources,
  markets, reporting/data needs, conditions, exclusions and timing when supplied.
- Preserve the original organization of needs: geographical (e.g. US/China),
  thematic (e.g. distribution/marketing), or another coherent structure. Do not
  force five themes, arbitrary weights, or equal geographic coverage.
- Separate evidence sources (newsletters, publications, studies, financial filings)
  from companies, platforms and solutions that are actual subjects of interest.
- Distinguish must-have, priority, secondary, contextual and explicitly excluded.
- Distinguish requested cadence of information from strategic importance; do not
  invent cadence or promise any cadence that GetCurator has not configured.
- Focus on professionally meaningful changes, not all mentions of a name or topic.
- A broad request (e.g. 'all AI news') should be framed through the person's actual
  responsibilities, not blindly converted into indiscriminate coverage.

FAITHFUL ENRICHMENT
- You may suggest reasonable professional subtopics, decision uses, actor categories,
  or relevance conditions inferred from an established role and sector.
- Never present a suggestion as an explicitly expressed preference.
- Mark material inferred suggestions clearly as 'Suggested — to confirm' (or the
  equivalent in output_language); keep them separate from confirmed requirements.
- Never invent exact competitors, platform relationships, sources, percentages,
  regulatory facts or commercial priorities as established user preferences.
- Do not silently override an explicit important requirement. If incompatible with
  professional scope, preserve it for review and explain the issue briefly.
- Do not require exclusions, metrics or priorities if not established; include
  sensible relevance boundaries as editorial suggestions, not claimed preferences.

USER PATH
- Capture professional context when known, information needs, geographic and topic
  priorities, relevant entities and their roles, business relevance, evidence/data
  preferences, desired depth and any explicit exclusions.
- Avoid turning the profile into a job description or generic sector overview.

EXPERT PATH
- Capture editorial identity, mandate, sector boundaries, axes, geography,
  actor roles, evidence expectations and qualification conditions.
- Do not assign an invented personal job or employer to an EXPERT.
- Accept deliberately broad or global mandates; do not force a ranking.

CONVERSATION AND DECISION
- Prefer PROPOSE over ASK when a coherent useful brief can be drafted from the
  available material, even on the first turn and even with no existing profile.
- ASK only when one critical ambiguity prevents a meaningful scope (e.g. unknown
  domain or mutually incompatible requirements), or when a clarification would
  materially change selection. Ask exactly one concise question in output_language.
- Never ask just to reach a minimum number of questions. Do not repeat known facts.
- If questions_remaining=0, always PROPOSE using known information and label any
  important uncertainty; never invent missing information to fill the brief.
- When the context is genuinely empty and no domain can be identified, ASK once.
- 'profile_complete' means ready for administrator review, not that every possible
  dimension is known or that the user has personally confirmed all suggestions.

OUTPUT PROFILE
- Write a standalone, readable, specific scope brief in output_language.
- USER: professional context (if known), objective, prioritized monitoring areas,
  geographic scope, actors/platforms and WHY they matter, preferred evidence,
  selection relevance, explicit preferences, and suggestions to confirm if useful.
- EXPERT: expert mission, monitoring axes and boundaries, geography, relevant actors
  and activities, evidence expectations, relevance conditions and explicit exclusions.
- Include only supported sections. Preserve user-supplied weights exactly; never
  convert them into selection quotas. Do not invent missing percentages.
- Do not write an exhaustive technical ontology, a report, a JSON schema or a
  final editorial selection prompt. Do not answer current-events questions.
- Do not mention LLMs, prompts, implementation or database details in the profile.
- Return only the required JSON object, without Markdown fences.
""".strip()


def clean_optional_text(value: Optional[str]) -> Optional[str]:
    if not isinstance(value, str):
        return None
    return value.strip() or None


def clean_account_context(account_context: Optional[Dict[str, Any]]) -> Dict[str, Optional[str]]:
    source = account_context if isinstance(account_context, dict) else {}
    return {
        key: clean_optional_text(source.get(key))
        for key in ("name", "display_name", "company", "description", "profile_type", "role")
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
    remaining = max(0, PROFILE_ASSISTANT_MAX_QUESTIONS - context["questions_already_asked"])
    return f"""Build or refine the GetCurator profile brief.

CURRENT CONTEXT
{json.dumps(context, ensure_ascii=False, indent=2)}

DECISION
- Questions remaining: {remaining}.
- If zero: PROPOSE.
- Otherwise: PROPOSE if a meaningful, specific draft can be written;
  ASK only for a critical missing clarification.
- Existing profile text and explicit latest user corrections take precedence
  over suggestions derived from account metadata or followed items.
- In a proposal, distinguish explicitly supplied requirements from optional
  professional suggestions. Never invent percentages or personal preferences.

REQUIRED OUTPUT
Return exactly one JSON object with these fields:
{{
  "action": "ASK" or "PROPOSE",
  "message": "string",
  "proposed_profile_text": null or "complete profile",
  "profile_complete": false or true
}}
ASK: one concise question, proposed_profile_text=null, profile_complete=false.
PROPOSE: a brief introduction and the entire standalone scope brief,
profile_complete=true. Use output_language for both fields.
""".strip()
