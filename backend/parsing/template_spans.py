"""Named capture ranges shared by source template construction and validation."""


def named_spans(found,extra=()):
    # -606: a group that took part with an empty value (alarm RCV `By:` with no name) is still a slot.
    # Dropping it gave one rule two templates (`By:,` and `By:<*>,`) that no rule could satisfy.
    spans = sorted({found.span(name) for name in found.re.groupindex if found.start(name) >= 0}|set(extra))
    result = []
    for start, end in spans:
        if result and (start <= result[-1][1] or not found.string[result[-1][1]:start].strip()):
            result[-1] = (result[-1][0], max(result[-1][1], end))
        else:
            result.append((start,end))
    return result
