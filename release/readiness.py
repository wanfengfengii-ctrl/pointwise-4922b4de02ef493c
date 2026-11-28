from dataclasses import asdict, dataclass

from release.graph import pages_reaching_end, reachable_pages


@dataclass(frozen=True)
class RouteProblem:
    reason: str
    page_id: str
    action_code: str | None = None
    target_page_id: str | None = None

    def as_dict(self):
        return {key: value for key, value in asdict(self).items() if value is not None}


def check_readiness(graph, entry_page_id, terminal_page_ids):
    problems = [
        RouteProblem('missing_target', action.source_page_id, action.code, action.target_page_id)
        for action in graph.dangling
    ]
    if entry_page_id not in graph.pages:
        problems.append(RouteProblem('missing_entry', entry_page_id))
    for page_id in terminal_page_ids:
        if page_id not in graph.pages:
            problems.append(RouteProblem('missing_terminal', page_id))
        else:
            problems.extend(RouteProblem('terminal_has_action', page_id, action.code,
                                         action.target_page_id)
                            for action in graph.outgoing[page_id])
    if problems:
        return tuple(sorted(problems, key=lambda item: (item.page_id, item.action_code or '',
                                                        item.reason, item.target_page_id or '')))

    stranded = reachable_pages(graph, entry_page_id) - pages_reaching_end(graph, terminal_page_ids)
    return tuple(RouteProblem('cannot_finish', page_id) for page_id in sorted(stranded))
