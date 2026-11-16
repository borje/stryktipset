from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, Field

from . import generator, grading, reduce, svenskaspel

STATIC = Path(__file__).parent / "static"

app = FastAPI(title="Stryktipset radgenerator")


class MatchInput(BaseModel):
    oddsProbs: list[float] | None = Field(default=None, min_length=3, max_length=3)
    tips: list[int] | None = Field(default=None, min_length=3, max_length=3)
    folket: list[float] | None = Field(default=None, min_length=3, max_length=3)
    allowed: str | None = Field(default=None, pattern=r"^[1X2]{0,3}$", description='Tillåtna tecken, t.ex. "1X"')


class Weights(BaseModel):
    odds: float = Field(default=1.0, ge=0)
    tips: float = Field(default=0.0, ge=0)
    folket: float = Field(default=0.0, ge=0)


class GenerateRequest(BaseModel):
    matches: list[MatchInput] = Field(min_length=13, max_length=13)
    weights: Weights = Weights()
    value: float = Field(default=0.0, ge=0, le=2, description="Förskjutning mot understreckade tecken")
    rows: int = Field(default=100, ge=1, le=generator.MAX_ROWS)
    mode: Literal["slump", "sannolik", "garanti"] = "slump"
    guarantee: int = Field(default=12, ge=10, le=13, description="Garanti i antal rätt (läge garanti)")
    seed: int | None = None


class FileRequest(BaseModel):
    rows: list[str] = Field(min_length=1, max_length=generator.MAX_ROWS)
    drawNumber: int | None = None


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/api/draw")
def get_draw() -> dict:
    try:
        return svenskaspel.fetch_current_draw()
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"Kunde inte hämta från Svenska Spel: {exc}") from exc


@app.post("/api/generate")
def generate(req: GenerateRequest) -> dict:
    w = req.weights
    # probs = modellens bedömning (används för chans/visning);
    # sampling = förskjuten mot understreckade tecken (styr bara vilka rader som väljs).
    probs = [generator.blend(m.oddsProbs, m.tips, m.folket, (w.odds, w.tips, w.folket)) for m in req.matches]
    sampling = [
        generator.restrict(generator.value_tilt(p, m.folket, req.value), m.allowed)
        for p, m in zip(probs, req.matches)
    ]
    allowed = [m.allowed or "1X2" for m in req.matches]
    system_chance = 1.0
    for p, a in zip(probs, allowed):
        system_chance *= sum(v for s, v in zip(generator.SIGNS, p) if s in a)
    if req.mode == "garanti":
        try:
            rows = reduce.reduce_system(allowed, req.guarantee, sampling)
        except reduce.SystemTooLarge as exc:
            raise HTTPException(422, str(exc)) from exc
        if len(rows) > generator.MAX_ROWS:
            raise HTTPException(
                422,
                f"Det reducerade systemet blev {len(rows):,} rader".replace(",", " ")
                + ", över Svenska Spels gräns på 10 000. Spika fler matcher eller sänk garantin.",
            )
    else:
        rows = generator.generate(sampling, req.rows, req.mode, req.seed)
    return {
        "mode": req.mode,
        "guarantee": req.guarantee if req.mode == "garanti" else None,
        "fullSystemRows": reduce.system_size(allowed),
        "systemChance": system_chance,
        "probs": probs,
        "samplingProbs": sampling,
        "possibleRows": generator.possible_rows(sampling),
        "rows": rows,
        "rowProbs": [generator.row_probability(r, probs) for r in rows],
    }


@app.post("/api/file")
def make_file(req: FileRequest) -> PlainTextResponse:
    bad = [r for r in req.rows if len(r) != 13 or set(r) - set(generator.SIGNS)]
    if bad:
        raise HTTPException(422, f"Ogiltig rad: {bad[0]!r}")
    name = f"stryktipset_{req.drawNumber or date.today().isoformat()}_{len(req.rows)}rader.txt"
    return PlainTextResponse(
        generator.to_svenskaspel_file(req.rows),
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


class GradeRequest(BaseModel):
    drawNumber: int = Field(ge=1)
    rows: list[str] | None = Field(default=None, max_length=generator.MAX_ROWS)
    fileText: str | None = Field(default=None, max_length=300_000)


@app.post("/api/grade")
def grade(req: GradeRequest) -> dict:
    rows = req.rows or (grading.parse_rows_file(req.fileText) if req.fileText else [])
    rows = [r.upper() for r in rows if len(r) == 13 and not set(r.upper()) - set(generator.SIGNS)]
    if not rows:
        raise HTTPException(422, "Inga giltiga rader att rätta.")
    try:
        result = svenskaspel.fetch_result(req.drawNumber)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"Kunde inte hämta resultat från Svenska Spel: {exc}") from exc
    outcomes = [e["outcome"] for e in result["events"]]
    return {**result, "rows": rows, **grading.grade(rows, outcomes, result["payouts"])}
