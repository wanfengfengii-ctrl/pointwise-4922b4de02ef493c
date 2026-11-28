from collections import deque
from dataclasses import dataclass

from content.actions import DraftAction


@dataclass(frozen=True)
class RouteGraph:
    pages: frozenset[str]
    outgoing: dict[str, tuple[DraftAction, ...]]
    incoming: dict[str, tuple[str, ...]]
    dangling: tuple[DraftAction, ...]


def build_graph(draft):
    outgoing = {page: [] for page in sorted(draft.pages)}
    incoming = {page: [] for page in outgoing}
    dangling = []
    for action in sorted(draft.actions, key=lambda item: (item.source_page_id, item.code)):
        outgoing[action.source_page_id].append(action)
        if action.target_page_id in incoming:
            incoming[action.target_page_id].append(action.source_page_id)
        else:
            dangling.append(action)
    return RouteGraph(
        frozenset(outgoing),
        {page: tuple(actions) for page, actions in outgoing.items()},
        {page: tuple(sources) for page, sources in incoming.items()},
        tuple(dangling),
    )


def _walk(starts, neighbors):
    visited = set(starts)
    pending = deque(starts)
    while pending:
        for page in neighbors(pending.popleft()):
            if page not in visited:
                visited.add(page)
                pending.append(page)
    return visited


def reachable_pages(graph, entry_page_id):
    if entry_page_id not in graph.pages:
        return set()

    def successors(page):
        return (action.target_page_id for action in graph.outgoing[page]
                if action.target_page_id in graph.pages)

    return _walk((entry_page_id,), successors)


def pages_reaching_end(graph, terminal_page_ids):
    ends = tuple(sorted(set(terminal_page_ids) & graph.pages))
    return _walk(ends, graph.incoming.__getitem__)
