import pytest

from .fixtures import generate_media


@pytest.fixture(scope="session")
def generated_media(tmp_path_factory):
    directory = tmp_path_factory.mktemp("media")
    generate_media(directory)
    return directory
