from pulli.library import Library
from pulli.models.base import Model
from pulli.pipeline import Tools
from pulli.remote import RemoteSandbox
from pulli.sandbox import DockerSandbox, Toolbox
from pulli.seal import Kolam
from pulli.settings import Settings
from pulli.stages.retrieve import Index


def model(settings: Settings) -> Model:
    from pulli.models.ollama import Ollama
    from pulli.models.openai import OpenAICompatible

    if settings.model_host == "openai":
        return OpenAICompatible(settings.openai_url, settings.model, settings.openai_key.get_secret_value())
    return Ollama(settings.ollama_url, settings.model)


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
    )
