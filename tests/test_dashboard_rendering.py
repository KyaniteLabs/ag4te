"""Behavior checks for the decomposed master dashboard renderer."""

from archaeology.visualization.dashboard import generate_master_dashboard


def test_master_dashboard_renders_empty_project_collection():
    html = generate_master_dashboard([])

    assert html.startswith("<!DOCTYPE html>")
    assert 'id="chart-repo-commits"' in html


def test_master_dashboard_renders_featured_and_remaining_projects():
    projects = [
        {
            "name": "demo",
            "meta": {"commits": 12, "era_count": 2, "active_days": 4},
            "total_deliverables": 0,
            "deliverables": {},
            "visuals": [],
        },
        {
            "name": "secondary",
            "meta": {"commits": 3, "era_count": 1, "active_days": 2},
            "total_deliverables": 0,
            "deliverables": {},
            "visuals": [],
        },
    ]

    html = generate_master_dashboard(projects)

    assert 'class="featured-card"' in html
    assert "DEMO" in html
    assert 'class="project-card"' in html
    assert "SECONDARY" in html
    assert "12" in html


def test_master_dashboard_renders_api_section_and_chart_data():
    api_repos = [{"owner": "example", "name": "api-demo", "commits": 3, "language": "Python"}]

    html = generate_master_dashboard(
        [], api_section_html="<article>api-demo</article>", api_repos=api_repos
    )

    assert "All GitHub Repos (1)" in html
    assert "<article>api-demo</article>" in html
    assert '"Python"' in html
