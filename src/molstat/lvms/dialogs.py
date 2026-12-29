def no_rows_visible(page, origin: str) -> bool:
    if page.current_origin() != origin:
        raise RuntimeError("Unexpected LVMS origin")
    # Only recognize the exact visible message, never a generic error.
    return page.evaluate_safe(
        """(() => {
            const text = document.body?.innerText || '';
            return text.replace(/\\s+/g, ' ').includes(
                'Kunne ikke opprette rapporten. Melding: Ingen rader stemmer overens med ditt valg');
        })()"""
    ) is True
