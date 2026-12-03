""""""

def test_a_render_is_stored_as_the_renderer_sent_it(tmp_path):
    from engine.core.providers.base import RenderResult
    from engine.core.services.render_publication import stage

    original = b'synthetic artifact bytes'
    name = stage(tmp_path / 'renders', 'synthetic', RenderResult(original, 4, 4, 'synthetic', 1, ext='png'))
    assert name.startswith('synthetic_') and name.endswith('.png')
    assert (tmp_path / 'renders' / name).read_bytes() == original

def test_an_unsupported_extension_is_refused(tmp_path):
    import pytest
    from engine.core.providers.base import RenderResult
    from engine.core.services.render_publication import stage

    with pytest.raises(ValueError, match='extension'):
        stage(tmp_path / 'renders', 'synthetic', RenderResult(b'x', 4, 4, 'synthetic', 1, ext='svg'))
    assert not list((tmp_path / 'renders').iterdir())

def test_repeated_publication_never_overwrites_existing_artifacts(tmp_path):
    from engine.core.providers.base import RenderResult
    from engine.core.services.render_publication import stage

    result = RenderResult(b'synthetic artifact', 4, 4, 'synthetic', 1)
    first = stage(tmp_path / 'renders', 'same-key', result)
    second = stage(tmp_path / 'renders', 'same-key', result)
    assert first != second
    assert len(list((tmp_path / 'renders').iterdir())) == 2
