"""제출처별 AI 규정 자료(2026-11-25 확인).

- 값은 각 출판사 공식 정책 페이지에서 읽은 문장을 그대로 인용했다. 공식 페이지에 접근하지 못한 곳은 2차 자료로 적고
  verification 을 "secondary" 또는 "not_accessed" 로 표시한다(화면에 "원문 확인 필요"로 보임).
- 같은 출판사라도 학술지마다 더 엄격할 수 있다. 최종 판단은 그 학술지의 투고 규정과 편집자에게 있다.
- 규정에 적혀 있지 않은 것은 "unknown"(허락 필요와 같게 보수적으로 다룬다).
"""

POLICY_VERSION = "2026-11-25"

LEVELS = ("allowed", "disclosure", "permission", "prohibited", "unknown")
FEATURES = (
    "ai_illustration",        # AI 로 만든 설명 그림 · 개념도 · 배경 이미지
    "ai_video",               # AI 로 만든 영상 · 애니메이션(배경 · 장면 전환)
    "ai_cover",               # 표지 그림
    "ai_graphical_abstract",  # 그래픽 초록 · 목차(TOC) 그림
    "ai_processing",          # AI(머신러닝) 기반 화질 처리: 잡음 제거 · 해상도 올리기 등
    "ai_text_assist",         # AI 로 논문 읽기 · 값 찾기 · 글 초안
)
VERIFICATION = ("official", "official_partial", "secondary", "not_accessed", "user")

# 앱 규칙(어느 제출처든, 허용 버튼 없음): AI 가 연구 결과를 나타내는 이미지 · 데이터를 만들거나 바꾸지 않는다.
APP_RULES = ("ai_research_images_never",)


def _all(level: str) -> dict:
    return {f: level for f in FEATURES}


VENUES: dict[str, dict] = {
    "nature_portfolio": {
        "name": "Nature Portfolio (Nature and Nature journals)",
        "publisher": "Springer Nature",
        "verification": "secondary",
        "url": "https://www.nature.com/nature-portfolio/editorial-policies/ai",
        "levels": {
            "ai_illustration": "prohibited",
            "ai_video": "prohibited",
            "ai_cover": "prohibited",
            "ai_graphical_abstract": "prohibited",
            "ai_processing": "disclosure",
            "ai_text_assist": "disclosure",
        },
        "quotes": [
            {"features": ["ai_illustration", "ai_video", "ai_cover"], "status": "secondary",
             "url": "https://www.nature.com/articles/d41586-023-01546-4",
             "text": "Nature's stance will remain a simple 'no' to the inclusion of visual content created using generative AI."},
            {"features": ["ai_illustration", "ai_video", "ai_graphical_abstract"], "status": "secondary",
             "url": "https://www.nature.com/nature-portfolio/editorial-policies/ai",
             "text": "The use of generative AI or AI-assisted tools in the production of artwork such as for graphical abstracts is not permitted."},
            {"features": ["ai_processing"], "status": "secondary",
             "url": "https://www.nature.com/nature-portfolio/editorial-policies/ai",
             "text": "AI-assisted tools for image analysis, including enhancing image quality or extracting data, provided the use is fully transparent."},
        ],
        "disclosure": "State AI-assisted image processing in the Methods; label any permitted AI image as AI-generated.",
        "note": "The official policy page asked for a login and could not be read; quotes come from the 2023 Nature editorial and secondary summaries.",
    },
    "science_aaas": {
        "name": "Science journals (AAAS)",
        "publisher": "AAAS",
        "verification": "secondary",
        "url": "https://www.science.org/content/page/science-journals-editorial-policies",
        "levels": {
            "ai_illustration": "permission",
            "ai_video": "permission",
            "ai_cover": "permission",
            "ai_graphical_abstract": "permission",
            "ai_processing": "unknown",
            "ai_text_assist": "disclosure",
        },
        "quotes": [
            {"features": ["ai_illustration", "ai_video", "ai_cover", "ai_graphical_abstract"], "status": "secondary",
             "url": "https://www.timeshighereducation.com/node/729880",
             "text": "nor can the accompanying figures, images, or graphics be the products of such tools, without explicit permission from the editors"},
        ],
        "disclosure": "Disclose AI use in the cover letter and Acknowledgments; images need explicit editor permission.",
        "note": "The official page returned 403; the rule is taken from a 2023 report of the AAAS policy. Sources disagree on the current wording.",
    },
    "elsevier": {
        "name": "Elsevier journals (incl. Cell Press)",
        "publisher": "Elsevier",
        "verification": "official",
        "url": "https://www.elsevier.com/about/policies-and-standards/generative-ai-policies-for-journals",
        "levels": {
            "ai_illustration": "disclosure",
            "ai_video": "unknown",
            "ai_cover": "permission",
            "ai_graphical_abstract": "prohibited",
            "ai_processing": "unknown",
            "ai_text_assist": "disclosure",
        },
        "quotes": [
            {"features": ["ai_illustration"], "status": "official",
             "url": "https://www.elsevier.com/about/policies-and-standards/generative-ai-policies-for-journals",
             "text": "Authors may use AI tools to support the creation of certain types of explanatory images for publication"},
            {"features": ["ai_graphical_abstract"], "status": "official",
             "url": "https://www.elsevier.com/about/policies-and-standards/generative-ai-policies-for-journals",
             "text": "General-purpose generative AI image tools must not be used to create graphical abstracts."},
            {"features": ["ai_cover"], "status": "official",
             "url": "https://www.elsevier.com/about/policies-and-standards/generative-ai-policies-for-journals",
             "text": "Authors must obtain prior permission from the journal editor and publisher before submitting AI-generated cover art."},
            {"features": ["ai_processing"], "status": "official",
             "url": "https://www.elsevier.com/about/policies-and-standards/generative-ai-policies-for-journals",
             "text": "AI tools must not be used to create or alter images that represent primary observed or experimental data"},
        ],
        "disclosure": "Disclose AI use in the caption of each image and in the AI declaration immediately before the references.",
        "note": "Policy updated June 2026. Video is not addressed on the page.",
    },
    "wiley": {
        "name": "Wiley journals",
        "publisher": "Wiley",
        "verification": "official_partial",
        "url": "https://www.wiley.com/en-us/publish/article/ai-guidelines",
        "levels": {
            "ai_illustration": "disclosure",
            "ai_video": "unknown",
            "ai_cover": "unknown",
            "ai_graphical_abstract": "unknown",
            "ai_processing": "unknown",
            "ai_text_assist": "disclosure",
        },
        "quotes": [
            {"features": ["ai_illustration", "ai_processing"], "status": "official",
             "url": "https://www.wiley.com/en-us/publish/article/ai-guidelines",
             "text": "In your figure captions when AI generates or edits any visual content that appears in your manuscript."},
        ],
        "disclosure": "Figure captions for AI-generated or AI-edited visuals; Methods for AI used in the research.",
        "note": "Only part of the page could be read verbatim; summaries say AI-edited photographs are not permitted.",
    },
    "acs": {
        "name": "ACS Publications",
        "publisher": "American Chemical Society",
        "verification": "official",
        "url": "https://researcher-resources.acs.org/publish/aipolicy",
        "levels": {
            "ai_illustration": "disclosure",
            "ai_video": "unknown",
            "ai_cover": "disclosure",
            "ai_graphical_abstract": "prohibited",
            "ai_processing": "permission",
            "ai_text_assist": "disclosure",
        },
        "quotes": [
            {"features": ["ai_illustration"], "status": "official", "url": "https://researcher-resources.acs.org/publish/aipolicy",
             "text": "For AI-generated images or graphics, authors must also include a statement in the relevant figure caption"},
            {"features": ["ai_processing"], "status": "official", "url": "https://researcher-resources.acs.org/publish/aipolicy",
             "text": "Authors may not use generative AI to create, alter, or enhance"},
            {"features": ["ai_cover"], "status": "official", "url": "https://researcher-resources.acs.org/publish/aipolicy",
             "text": "AI-generated artwork is permitted for journal covers, provided authors must disclose their use of generative AI"},
            {"features": ["ai_graphical_abstract"], "status": "official", "url": "https://researcher-resources.acs.org/publish/aipolicy",
             "text": "AI-generated images cannot be used in ToC graphics, as there is no accompanying caption or disclosure mechanism"},
        ],
        "disclosure": "Brief disclosures in Acknowledgments; extensive use in Methods; AI images also in the figure caption.",
        "note": "Last updated November 6, 2026. Images representing research results must not be created, altered or enhanced with generative AI.",
    },
    "ieee": {
        "name": "IEEE journals",
        "publisher": "IEEE",
        "verification": "official",
        "url": "https://journals.ieeeauthorcenter.ieee.org/become-an-ieee-journal-author/publishing-ethics/guidelines-and-policies/submission-and-peer-review-policies/",
        "levels": {
            "ai_illustration": "disclosure",
            "ai_video": "disclosure",
            "ai_cover": "unknown",
            "ai_graphical_abstract": "unknown",
            "ai_processing": "unknown",
            "ai_text_assist": "disclosure",
        },
        "quotes": [
            {"features": ["ai_illustration", "ai_video", "ai_text_assist"], "status": "official",
             "url": "https://journals.ieeeauthorcenter.ieee.org/become-an-ieee-journal-author/publishing-ethics/guidelines-and-policies/submission-and-peer-review-policies/",
             "text": "(including but not limited to text, figures, images, and code) shall be disclosed in the acknowledgments section"},
        ],
        "disclosure": "Acknowledgments: name the AI system, the sections where it was used and the level of use.",
        "note": "Some IEEE societies add stricter rules.",
    },
    "aps": {
        "name": "APS (Physical Review journals)",
        "publisher": "American Physical Society",
        "verification": "official",
        "url": "https://journals.aps.org/authors/appropriate-use-ai-tools",
        "levels": {
            "ai_illustration": "disclosure",
            "ai_video": "unknown",
            "ai_cover": "unknown",
            "ai_graphical_abstract": "unknown",
            "ai_processing": "disclosure",
            "ai_text_assist": "disclosure",
        },
        "quotes": [
            {"features": ["ai_illustration"], "status": "official", "url": "https://journals.aps.org/authors/appropriate-use-ai-tools",
             "text": "AI can be used for data visualizations, but authors are responsible for verifying the accuracy of all AI-generated figures"},
            {"features": ["ai_illustration", "ai_processing"], "status": "official", "url": "https://journals.aps.org/authors/appropriate-use-ai-tools",
             "text": "Any AI use for figure generation should be mentioned and explained in the figure caption."},
        ],
        "disclosure": "Under the heading 'AI Use Disclosure' below the Conflicts of Interest statement; figure use also in the caption.",
        "note": "APS does not use AI-generated art for its own cover images.",
    },
    "taylor_francis": {
        "name": "Taylor & Francis journals",
        "publisher": "Taylor & Francis",
        "verification": "official",
        "url": "https://taylorandfrancis.com/our-policies/ai-policy/",
        "levels": {
            "ai_illustration": "disclosure",
            "ai_video": "unknown",
            "ai_cover": "unknown",
            "ai_graphical_abstract": "unknown",
            "ai_processing": "unknown",
            "ai_text_assist": "disclosure",
        },
        "quotes": [
            {"features": ["ai_illustration"], "status": "official", "url": "https://taylorandfrancis.com/our-policies/ai-policy/",
             "text": "Taylor & Francis does permit use of Generative AI tools to assist research data visualisations and conceptual illustrations"},
            {"features": ["ai_processing"], "status": "official", "url": "https://taylorandfrancis.com/our-policies/ai-policy/",
             "text": "Taylor & Francis does not permit the use of Generative AI in the creation or manipulation of outputs of research"},
        ],
        "disclosure": "A specific AI usage disclosure statement in the article.",
        "note": "Some journals may not allow AI beyond language improvement.",
    },
    "rsc": {
        "name": "Royal Society of Chemistry journals",
        "publisher": "RSC",
        "verification": "not_accessed",
        "url": "https://www.rsc.org/journals-books-databases/author-and-reviewer-hub/authors-information/ethics-and-integrity/",
        "levels": _all("unknown"),
        "quotes": [],
        "disclosure": "Check the RSC author guidelines.",
        "note": "The official page returned 403 and could not be read. Every feature is treated as needing confirmation.",
    },
}

UNDECIDED = {
    "name": "Undecided (all features, ask once each)",
    "publisher": None,
    "verification": "user",
    "url": None,
    "levels": _all("unknown"),
    "quotes": [],
    "disclosure": "Decide the venue before submission and check its policy again.",
    "note": None,
}


def venue_entry(publication: dict) -> tuple[str | None, dict, str]:
    """(제출처 키, 규정 자료, 규정 판). 미정이면 None, 직접 설정이면 'custom'."""
    key = publication.get("venue")
    if key is None:
        return None, UNDECIDED, POLICY_VERSION
    if key == "custom":
        custom = publication.get("custom") or {}
        levels = {f: (custom.get("levels") or {}).get(f, "unknown") for f in FEATURES}
        entry = {"name": custom.get("name") or "Custom", "publisher": None, "verification": "user", "url": custom.get("url"),
                 "levels": levels, "quotes": [], "disclosure": custom.get("disclosure") or "", "note": None}
        version = "custom:" + ",".join(f"{f}={levels[f]}" for f in FEATURES)
        return "custom", entry, version
    return key, VENUES[key], POLICY_VERSION
