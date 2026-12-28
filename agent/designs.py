from functools import partial

from agent import multi, single

DESIGNS = {
    "single": single.investigate,
    # The single agent with the specialists' advice, to tell better advice from better structure.
    "single-advised": partial(
        single.investigate, advice=tuple(s.advice for s in multi.SPECIALISTS.values())
    ),
    "multi": multi.investigate,
}
