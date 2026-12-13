"""Locate actual visible ranking controls in UI regressions, including after scrolling."""


def row_editor(ranking, number):
    view = ranking.scrollArea
    index = view.model().index(number)
    if not view.indexWidget(index):
        view.scrollTo(index)
        view.syncRows()
    widget = view.indexWidget(index)
    assert widget is not None and widget.isVisible(), f'No visible editor at row {number}'
    assert widget.championId == view.model().rows[number].championId
    return widget


def row_editors(ranking):
    for row in range(ranking.scrollArea.model().rowCount()):
        yield row_editor(ranking, row)
