import logging

import httpx
from django.conf import settings

logger = logging.getLogger(__name__)


class WorkflowDispatchError(Exception):
    pass


def dispatch_scrape_workflow():
    if not settings.GITHUB_TOKEN or not settings.GITHUB_REPOSITORY:
        raise WorkflowDispatchError(
            "La ejecución manual requiere configurar GitHub Actions en Render."
        )
    url = (
        "https://api.github.com/repos/"
        f"{settings.GITHUB_REPOSITORY}/actions/workflows/"
        f"{settings.GITHUB_WORKFLOW_ID}/dispatches"
    )
    try:
        response = httpx.post(
            url,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {settings.GITHUB_TOKEN}",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            json={"ref": settings.GITHUB_REF},
            timeout=10,
        )
    except httpx.HTTPError as exc:
        logger.warning("GitHub workflow dispatch could not connect (%s).", type(exc).__name__)
        raise WorkflowDispatchError(
            "No fue posible contactar a GitHub Actions. Inténtalo más tarde."
        ) from exc
    if response.status_code != 204:
        logger.warning(
            "GitHub workflow dispatch returned HTTP %s.", response.status_code
        )
        raise WorkflowDispatchError(
            "GitHub Actions rechazó la solicitud. Revisa la configuración del workflow."
        )
