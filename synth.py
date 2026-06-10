#!/usr/bin/env python3

import argparse
import math
import threading
import sys
import numpy as np
import sounddevice as sd
import mido

SAMPLE_RATE = 48000
BLOCK_SIZE = 256  # ~5.3ms latency at 48kHz
AMPLITUDE = 0.708  # -3dBFS

ATTACK_SAMPLES = int(0.010 * SAMPLE_RATE)   # 10ms attack
RELEASE_SAMPLES = int(0.010 * SAMPLE_RATE)  # 10ms release

def midi_note_to_freq(note):
    return 440.0 * (2.0 ** ((note - 69) / 12.0))

class Voice:
    # represents a single sounding note
    def __init__(self, note, velocity=127, waveform="sawtooth"):
        self.note = note
        self.velocity = velocity / 127.0
        self.waveform = waveform
        self.freq = midi_note_to_freq(note)
        self.phase = 0.0
        self.phase_inc = self.freq / SAMPLE_RATE

        # envelope state: attack, sustain, release, done
        self.env_state = "attack"
        self.env_pos = 0
        self.env_level = 0.0

    def release(self, velocity=64):
        if self.env_state != "done":
            self.env_state = "release"
            self.env_pos = 0

    def generate(self, n_samples):
        # generate n_samples of audio, returning a numpy array
        out = np.zeros(n_samples)
        for i in range(n_samples):
            # envelope
            if self.env_state == "attack":
                self.env_level = self.env_pos / ATTACK_SAMPLES
                self.env_pos += 1
                if self.env_pos >= ATTACK_SAMPLES:
                    self.env_state = "sustain"
                    self.env_level = 1.0
            elif self.env_state == "sustain":
                self.env_level = 1.0
            elif self.env_state == "release":
                self.env_level = 1.0 - (self.env_pos / RELEASE_SAMPLES)
                self.env_pos += 1
                if self.env_pos >= RELEASE_SAMPLES:
                    self.env_state = "done"
                    self.env_level = 0.0
            else:
                # done
                break

            # waveform sample
            if self.waveform == "sawtooth":
                sample = 2.0 * (self.phase - math.floor(self.phase + 0.5))
            elif self.waveform == "sine":
                sample = math.sin(2.0 * math.pi * self.phase)
            elif self.waveform == "square":
                sample = 1.0 if self.phase < 0.5 else -1.0
            elif self.waveform == "triangle":
                p = self.phase
                sample = 4.0 * p - 1.0 if p < 0.5 else 3.0 - 4.0 * p
            else:
                sample = 2.0 * (self.phase - math.floor(self.phase + 0.5))

            out[i] = sample * self.env_level * self.velocity * AMPLITUDE
            self.phase = (self.phase + self.phase_inc) % 1.0

        return out

    def is_done(self):
        return self.env_state == "done"


class Synth:
    def __init__(self, waveform="sawtooth", polyphony=False):
        self.waveform = waveform
        self.polyphony = polyphony
        self.voices = {}      # note -> Voice, active voices
        self.lock = threading.Lock()

    def note_on(self, note, velocity):
        with self.lock:
            if velocity == 0:
                # treat zero-velocity note-on as note-off
                self._note_off(note)
                return
            if not self.polyphony:
                # monophonic: release all current voices
                for v in self.voices.values():
                    v.release()
                self.voices = {}
            self.voices[note] = Voice(note, velocity, self.waveform)

    def note_off(self, note, velocity=64):
        with self.lock:
            self._note_off(note)

    def _note_off(self, note):
        if note in self.voices:
            self.voices[note].release()

    def generate(self, n_samples):
        with self.lock:
            if not self.voices:
                return np.zeros(n_samples)
            mixed = np.zeros(n_samples)
            done_notes = []
            for note, voice in self.voices.items():
                mixed += voice.generate(n_samples)
                if voice.is_done():
                    done_notes.append(note)
            for note in done_notes:
                del self.voices[note]
            # soft clip to avoid hard clipping on polyphony
            np.clip(mixed, -1.0, 1.0, out=mixed)
            return mixed


def list_midi_ports():
    inputs = mido.get_input_names()
    if inputs:
        print("Available MIDI input ports:")
        for name in inputs:
            print(f"  {name}")
    else:
        print("No MIDI input ports found.")


def open_midi_port(device_name=None):
    if device_name:
        try:
            return mido.open_input(device_name)
        except Exception as e:
            print(f"Could not open MIDI port '{device_name}': {e}", file=sys.stderr)
            sys.exit(1)
    # open default/first available port
    names = mido.get_input_names()
    if not names:
        print("No MIDI input ports available. Is a controller connected?", file=sys.stderr)
        sys.exit(1)
    print(f"Using MIDI port: {names[0]}")
    return mido.open_input(names[0])


def midi_listener(port, synth):
    # runs in a thread, feeds MIDI events into the synth
    for msg in port:
        if msg.type == "note_on":
            synth.note_on(msg.note, msg.velocity)
        elif msg.type == "note_off":
            synth.note_off(msg.note, msg.velocity)


def main():
    parser = argparse.ArgumentParser(description="MIDI soft synthesizer.")
    parser.add_argument("--midi-device", metavar="NAME",
                        help="MIDI input port name to connect to")
    parser.add_argument("--list-midi", action="store_true",
                        help="List available MIDI input ports and exit")
    parser.add_argument("--sawtooth", action="store_true", default=True,
                        help="Use sawtooth waveform (default)")
    parser.add_argument("--sine", action="store_true",
                        help="Use sine waveform")
    parser.add_argument("--square", action="store_true",
                        help="Use square waveform")
    parser.add_argument("--triangle", action="store_true",
                        help="Use triangle waveform")
    parser.add_argument("--polyphony", action="store_true",
                        help="Enable polyphonic playback")
    args = parser.parse_args()

    if args.list_midi:
        list_midi_ports()
        return

    # determine waveform
    waveform = "sawtooth"
    if args.sine:
        waveform = "sine"
    elif args.square:
        waveform = "square"
    elif args.triangle:
        waveform = "triangle"

    print(f"Waveform: {waveform}")
    print(f"Polyphony: {'on' if args.polyphony else 'off (monophonic)'}")
    print("Waiting for MIDI input. Ctrl+C to quit.")

    synth = Synth(waveform=waveform, polyphony=args.polyphony)

    port = open_midi_port(args.midi_device)

    # start MIDI listener thread
    midi_thread = threading.Thread(target=midi_listener, args=(port, synth), daemon=True)
    midi_thread.start()

    def audio_callback(outdata, frames, time, status):
        samples = synth.generate(frames)
        outdata[:, 0] = samples

    try:
        with sd.OutputStream(
            samplerate=SAMPLE_RATE,
            blocksize=BLOCK_SIZE,
            channels=1,
            dtype="float32",
            callback=audio_callback,
        ):
            # block main thread until Ctrl+C
            threading.Event().wait()
    except KeyboardInterrupt:
        print("\nExiting.")
    finally:
        port.close()


if __name__ == "__main__":
    main()
