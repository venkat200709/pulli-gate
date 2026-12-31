from pulli.library import Library
from pulli.models.base import Model
from pulli.pipeline import Tools
from pulli.recipe import recipe
from pulli.remote import RemoteSandbox
from pulli.sandbox import DockerSandbox, Toolbox
from pulli.seal import Kolam
from pulli.settings import Settings
from pulli.shapes import Options
from pulli.stages.retrieve import MADE_WITH, Index


def model(settings: Settings) -> Model:
    from pulli.models.ollama import Ollama
    from pulli.models.openai import OpenAICompatible

    if settings.model_host == "openai":
        key = settings.openai_key.get_secret_value()
        return OpenAICompatible(settings.openai_url, settings.model, key, settings.openai_effort)
    return Ollama(settings.ollama_url, settings.model)


def _options(settings: Settings) -> Options:
    from pulli.models import ollama, openai

    return openai.options(settings.openai_effort) if settings.model_host == "openai" else ollama.OPTIONS


def sandbox(settings: Settings) -> Toolbox:
    if settings.runner_socket:
        return RemoteSandbox(str(settings.runner_socket), settings.sandbox_seconds)
    return DockerSandbox(settings.sandbox_image, settings.sandbox_seconds)


def tools(settings: Settings) -> Tools:
    library = Library(settings.controls_dir)
    return Tools(
        model=model(settings),
        sandbox=sandbox(settings),
        library=library,
        index=Index(library),
        kolam=Kolam(settings.kolam_dir),
        default_region=settings.default_region,
        recipe=recipe(settings.model, _options(settings), library.version, MADE_WITH),
    )
