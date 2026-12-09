"""Preparação de um turno de voz com o contrato de eventos do Harness."""
from dataclasses import replace
from time import monotonic

from core.exceptions import AssistenteError
from core.interaction import InteractionRequest, TurnInteraction

from .audio import capture
from .wake import wake_command


def transcribe(recognizer, audio, turn, *, captured_at=None, speech_ended_at=None, word_timestamps=False):
    turn.emit("voice_transcribing", "transcribing", audio_s=audio.seconds)
    result = recognizer.transcribe(audio, turn.checkpoint, **({"word_timestamps": True} if word_timestamps else {}))
    turn.checkpoint()
    available_at = monotonic()
    turn.emit("voice_transcription_available", "transcription_available", audio_s=result.audio_s,
              processing_s=result.processing_s, cpu_s=result.cpu_s, language=result.language, result_state=result.state,
              audio_metrics=result.audio_metrics, warnings=result.warnings,
              capture_to_transcript_s=available_at - captured_at if captured_at is not None else None,
              estimated_speech_to_transcript_s=available_at - speech_ended_at if speech_ended_at is not None else None)
    return result


def listen(recognizer, config, request, *, events=None, review=None, suspect_review=None, record=capture, wake_audio=None):
    """Produz um pedido revisado e o observador para a sequência do mesmo turno."""
    turn = TurnInteraction(request, request.session_id, events, None)
    started = monotonic()
    try:
        turn.emit("voice_activated", "preparing")
        if wake_audio is not None and not wake_audio.pcm:
            turn.checkpoint()
            turn.emit("voice_no_speech", "idle")
            return None, None
        recognizer.prepare(turn.checkpoint, turn.emit)
        while True:
            speech_ended_at = None

            def capture_event(kind, state, **data):
                nonlocal speech_ended_at
                if kind == "voice_end_silence":
                    speech_ended_at = monotonic() - data["end_silence_s"]
                turn.emit(kind, state, **data)

            if wake_audio is None:
                turn.emit("voice_opening_input", "opening_input")
                audio = record(config, turn.checkpoint, capture_event)
            else:
                audio = wake_audio
            captured_at = monotonic()
            turn.checkpoint()
            if not audio.pcm:
                turn.emit("voice_no_speech", "idle")
                return None, None
            result = transcribe(recognizer, audio, turn, captured_at=captured_at, speech_ended_at=speech_ended_at,
                                word_timestamps=wake_audio is not None)
            if wake_audio is not None:
                result = replace(result, text=wake_command(result, audio, config))
            if not result.text.strip():
                turn.emit("voice_empty_transcript", "idle")
                return None, None
            reviewer = review or (suspect_review if result.state == "suspect" else None)
            if result.state == "suspect" and reviewer is None:
                turn.emit("voice_suspect_transcript", "cancelled")
                return None, None
            if reviewer:
                turn.emit("voice_review_requested", "awaiting_review")
                text = reviewer(result)
            else:
                text = result.text
            turn.checkpoint()
            if text is not None or wake_audio is not None:
                break
        if not text or not text.strip():
            turn.emit("voice_discarded", "cancelled")
            return None, None
        turn.emit("voice_request_ready", "processing", voice_s=monotonic() - started)
        return replace(request, text=text.strip()), (
            lambda event: events(replace(event, sequence=turn.sequence + event.sequence))) if events else None
    except (KeyboardInterrupt, EOFError):
        request.cancellation.set()
        turn.emit("voice_cancelled", "cancelled")
        raise
    except AssistenteError:
        turn.emit("voice_failed", "failed", stage=turn.state)
        raise


def request_for(agent):
    return InteractionRequest("", session_id=agent.sessions.active if agent.sessions else None,
                              agent_id=agent.identity, source="voice")
