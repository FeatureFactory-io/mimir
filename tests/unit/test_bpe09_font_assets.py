from scripts.operations.bpe09_browser_assets import font_page


def test_font_page_with_real_dependencies_preserves_requested_stylesheet_and_script():
    source = """<link rel="preconnect" href="https://fonts.gstatic.com">
    <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Montserrat&amp;display=swap">
    <script src="https://kit.fontawesome.com/example.js" crossorigin="anonymous"></script>"""
    page = font_page(source)
    assert 'preconnect' not in page
    assert 'family=Montserrat&amp;display=swap' in page
    assert 'crossorigin="anonymous"' in page
    assert 'fa-solid' in page
