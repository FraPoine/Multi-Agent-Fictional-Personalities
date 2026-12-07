"""Local bilingual quiz; private sampling and correctness remain server-side."""

from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from multi_agent_personalities.evaluation.benchmark_human import RATER_ID
from multi_agent_personalities.evaluation.bilingual_benchmark import require_bilingual_review
from multi_agent_personalities.evaluation.bilingual_human import participant_view, screen_participant, start_session, submit_short_response
from multi_agent_personalities.web.rater_app import NAMES, templates


DISCLAIMER = "* La versione italiana è una traduzione della versione originale inglese. Le risposte degli agenti non sono state generate direttamente in italiano."
TEXT = {
    "en": {
        "title": "Blind character identification", "instructions": "Identify which character generated each of six anonymous responses and rate your confidence.",
        "privacy": "Participation is voluntary. Use a pseudonymous identifier, not your name or email. We save your chosen language, previous quiz exposure, familiarity, assigned trials, answers, confidence and timestamps.",
        "id": "Pseudonymous participant identifier", "begin": "Begin or resume", "familiarity": "Character familiarity",
        "screen_instructions": "Complete this once before seeing responses. All familiarity levels may participate.",
        "scores": ["I do not know this character", "I recognize the name only", "I know the character reasonably well", "I know the character very well"],
        "previous": "Have you previously seen or completed an earlier version of this recognition quiz?", "yes": "Yes", "no": "No",
        "save": "Save and begin", "question": "Who generated this response?", "confidence": "Confidence (1 = low, 5 = high)",
        "submit": "Submit and continue", "progress": "Question", "complete": "Thank you — evaluation complete.",
        "submitted": "Responses submitted", "invalid": "Unable to accept this submission. Check the identifier, required fields and next unanswered question. Your session language cannot be changed.",
        "language": "Choose a language before seeing any responses. This choice is fixed for the session.",
    },
    "it": {
        "title": "Riconoscimento anonimo dei personaggi", "instructions": "Identifica quale personaggio ha generato ciascuna delle sei risposte anonime e indica quanto sei sicuro della tua scelta.",
        "privacy": "La partecipazione è volontaria. Usa un identificativo pseudonimo, non il tuo nome o indirizzo email. Registriamo lingua scelta, precedente esposizione al quiz, familiarità, prove assegnate, risposte, sicurezza e orari di invio.",
        "id": "Identificativo pseudonimo del partecipante", "begin": "Inizia o riprendi", "familiarity": "Familiarità con i personaggi",
        "screen_instructions": "Compila questa sezione una sola volta prima di vedere le risposte. Puoi partecipare con qualsiasi livello di familiarità.",
        "scores": ["Non conosco questo personaggio", "Riconosco soltanto il nome", "Conosco abbastanza bene il personaggio", "Conosco molto bene il personaggio"],
        "previous": "Hai già visto o completato una versione precedente di questo quiz di riconoscimento?", "yes": "Sì", "no": "No",
        "save": "Salva e inizia", "question": "Quale personaggio ha generato questa risposta?", "confidence": "Sicurezza della scelta (1 = bassa, 5 = alta)",
        "submit": "Invia e continua", "progress": "Domanda", "complete": "Grazie — valutazione completata.",
        "submitted": "Risposte inviate", "invalid": "Invio non accettato. Controlla identificativo, campi obbligatori e prossima domanda senza risposta. Non puoi cambiare la lingua della sessione.",
        "language": "Scegli una lingua prima di vedere le risposte. La scelta resta fissa per la sessione.",
    },
}


def create_bilingual_rater_app(*, benchmark_directory: Path) -> FastAPI:
    directory = Path(benchmark_directory)
    require_bilingual_review(directory)
    app = FastAPI(title="Short bilingual recognition quiz")
    names = {**NAMES, "professor_layton": "Professor Layton"}

    def display(request, rater_id="", *, error=False, status=200, requested_language=None):
        try:
            session, trial, count = participant_view(directory, rater_id, language=requested_language)
        except (ValueError, OSError, KeyError) as failure:
            if requested_language is not None:
                return display(request, rater_id, error=True, status=400)
            raise HTTPException(status_code=503, detail="Reviewed benchmark or session storage is unavailable") from failure
        language = session.language if session else "en"
        # Never pass assignments, answer mappings, provenance or analysis into HTML.
        context = {
            "language": language, "text": TEXT[language], "disclaimer": DISCLAIMER, "rater_id": rater_id,
            "started": session is not None, "screened": session is not None and session.familiarity is not None,
            "trial": trial, "count": count, "complete": session is not None and count == 6,
            "names": names, "error": TEXT[language]["invalid"] if error else None,
            "candidates": [(value, names[value]) for value in session.candidate_order[trial.trial_id]] if trial else [],
        }
        return templates.TemplateResponse(request=request, name="bilingual_rater.html", context=context, status_code=status)

    @app.get("/", response_class=HTMLResponse)
    async def home(request: Request, rater_id: str = "", language: str | None = None):
        if rater_id and not RATER_ID.fullmatch(rater_id):
            return display(request, error=True, status=400)
        return display(request, rater_id, requested_language=language)

    @app.post("/sessions", response_class=HTMLResponse)
    async def begin(request: Request, rater_id: Annotated[str, Form()], language: Annotated[str, Form()]):
        try:
            start_session(directory, rater_id, language)
        except (ValueError, OSError, KeyError):
            return display(request, rater_id if RATER_ID.fullmatch(rater_id) else "", error=True, status=400)
        return RedirectResponse(f"/?rater_id={rater_id}", status_code=303)

    @app.post("/familiarity", response_class=HTMLResponse)
    async def familiarity(request: Request, rater_id: Annotated[str, Form()], prior_exposure: Annotated[str, Form()],
                          sherlock_holmes: Annotated[str, Form()], hercule_poirot: Annotated[str, Form()],
                          professor_layton: Annotated[str, Form()], language: Annotated[str | None, Form()] = None):
        try:
            if prior_exposure not in ("yes", "no"):
                raise ValueError("previous exposure must be explicitly answered")
            screen_participant(directory, rater_id, {"sherlock_holmes": int(sherlock_holmes), "hercule_poirot": int(hercule_poirot),
                                                   "professor_layton": int(professor_layton)}, prior_exposure == "yes", language=language)
        except (ValueError, OSError, KeyError):
            return display(request, rater_id if RATER_ID.fullmatch(rater_id) else "", error=True, status=400)
        return RedirectResponse(f"/?rater_id={rater_id}", status_code=303)

    @app.post("/responses", response_class=HTMLResponse)
    async def response(request: Request, rater_id: Annotated[str, Form()], trial_id: Annotated[str, Form()],
                       selected_character_id: Annotated[str, Form()], confidence: Annotated[str, Form()],
                       language: Annotated[str | None, Form()] = None):
        try:
            submit_short_response(directory, rater_id, trial_id, selected_character_id, int(confidence), language=language)
        except (ValueError, OSError, KeyError):
            return display(request, rater_id if RATER_ID.fullmatch(rater_id) else "", error=True, status=400)
        return RedirectResponse(f"/?rater_id={rater_id}", status_code=303)

    return app
