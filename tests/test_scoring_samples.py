"""Readable end-to-end scoring cases. Values cross-checked with the TS scoreJob (tests/fixtures/ts_expected.json)."""

from app.core.scoring.engine import MIN_SCORE, JobText, score_job, score_jobs


def job(title: str, description: str, location: str = "Brazil", company: str = "Acme") -> JobText:
    return JobText(title=title, company=company, location=location, description=description)


def rules_fired(title: str, description: str, location: str = "Brazil") -> dict[str, int]:
    return {a.rule: a.points for a in score_job(job(title, description, location)).adjustments}


def test_pleno_remote_react_job_scores_high() -> None:
    result = score_job(
        job(
            "Desenvolvedor Front-end Pleno (React)",
            "Vaga 100% remoto. Buscamos pessoa desenvolvedora com experiência em React, TypeScript, Next.js e testes "
            "com Jest. Diferenciais: Redux, Tailwind e Storybook.",
            "São Paulo, SP, Brazil",
        )
    )
    assert result.qualified
    assert result.score == 199
    assert result.track == "fullstack"
    assert {a.rule: a.points for a in result.adjustments} == {"work_modality": 60, "seniority": 60}


def test_hybrid_is_excluded() -> None:
    result = score_job(job("Frontend Developer React - Híbrido", "React, TypeScript", "São Paulo, SP"))
    assert not result.qualified
    assert result.rejection_reason == "below_min_score"
    assert rules_fired("Frontend Developer React - Híbrido", "React") == {"work_modality": -300}


def test_hybrid_apps_are_mobile_tech_not_schedule() -> None:
    fired = rules_fired("Desenvolvedor Mobile Pleno", "100% remoto. Aplicativos híbridos com React Native.")
    assert fired["work_modality"] == 60


def test_home_city_onsite_counts_as_remote() -> None:
    fired = rules_fired("Desenvolvedor Front-end", "Trabalho presencial. React.", "Cuiabá, Mato Grosso, Brazil")
    assert fired["work_modality"] == 60


def test_off_stack_and_off_role_titles_are_excluded() -> None:
    for title in ("Desenvolvedor Java Pleno", "SharePoint Developer", "Estágio em Desenvolvimento Front-end"):
        result = score_job(job(title, "Remoto. React, JavaScript, TypeScript."))
        assert not result.qualified, title
        assert {a.rule: a.points for a in result.adjustments}["stack_mismatch"] == -300


def test_requirements_exclusions() -> None:
    assert not score_job(job("Desenvolvedor React Pleno", "Remoto. 6+ anos de experiência com React.")).qualified
    assert score_job(job("Frontend Engineer", "Remote. 3-7 years of experience with React and TypeScript.")).qualified


def test_gig_platform_penalty_lowers_score() -> None:
    result = score_job(job("Senior React Developer", "Remote. React, TypeScript, Node.js.", company="Turing"))
    assert {a.rule: a.points for a in result.adjustments}["gig_platform"] == -80
    assert result.score == 40


def test_international_market_rules() -> None:
    latam = JobText("Junior React Developer", "Nearshore Inc", "Latin America", "Remote, LATAM. React, TypeScript.")
    us = JobText("Junior Frontend Engineer", "US Corp", "Austin, TX", "Remote. React. 401(k) match.")
    latam_rules = {a.rule: a.points for a in score_job(latam, "international").adjustments}
    us_rules = {a.rule: a.points for a in score_job(us, "international").adjustments}
    assert latam_rules["abroad_eligibility"] == 50
    assert latam_rules["seniority"] == 60
    assert us_rules["abroad_eligibility"] == -150


def test_rejections_are_explained() -> None:
    assert score_job(job("Gerente Comercial", "Gestão de vendas.")).rejection_reason == "no_keywords"
    low = score_job(job("Analista de Suporte", "Conhecimento básico em HTML e Linux."))
    assert low.rejection_reason == "below_min_score"
    assert low.score < MIN_SCORE


def test_score_jobs_keeps_qualified_sorted_desc() -> None:
    jobs = [
        job("Analista de Suporte", "HTML e Linux."),
        job("Desenvolvedor React", "Remoto. React."),
        job("Desenvolvedor Front-end Pleno", "Remoto. React, TypeScript, Next.js."),
    ]
    scores = [result.score for _, result in score_jobs(jobs)]
    assert len(scores) == 2
    assert scores == sorted(scores, reverse=True)
