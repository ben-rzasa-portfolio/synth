# MIDI soft synthesizer

Ben Rzasa

## What Was Done

Wrote `synth.py`, a monophonic MIDI soft synthesizer in Python using 
`mido`/`python-rtmidi` for MIDI input and `sounddevice` for audio output

The synth opened a MIDI input port (defaulting to the first available, or 
a named port via `--midi-device`) and listened for `note_on` and `note_off` events

Zero-velocity `note_on` messages were treated as `note_off` per the spec

Each note was rendered as a sawtooth wave at -3dBFS (amplitude 0.708) with a 
fixed 10ms linear attack and 10ms linear release envelope. Audio was driven via
a `sounddevice` callback with a 256-sample block size (~5.3ms latency at 48kHz),
keeping latency well under the 10ms target

Bonus features implemented:

- `--midi-device NAME`: connect directly to a named MIDI port
- `--list-midi`: list available MIDI input ports and exit
- `--sine`, `--square`, `--triangle`: alternate waveforms
- `--polyphony`: enable polyphonic playback (mixes all active voices, soft-clips output)
- MIDI KEY ON velocity: note amplitude scaled by velocity

## How it Went

The synth code itself was straightforward. The main challenge was ensuring the 
envelope and phase state updated sample-by-sample inside the audio callback 
without introducing pops or clicks. The threading lock between the MIDI listener thread and the audio callback kept voice state consistent without noticeable overhead at this block size.

Getting MIDI working on Windows took considerably more effort.The Microsoft Store 
version of Python runs in an app sandbox that blocks access to system MIDI devices 
entirely`rtmidi` returned no ports regardless of what was installed. Switching to Python 
3.12 installed via Scoop (`scoop install python312`) resolved the sandbox issue.
loopMIDI also required a full uninstall, reboot, and clean reinstall as 
administrator before its virtual driver registered correctly with WinMM. 

Once both were in place, 
`rtmidi.MidiIn(rtmidi.API_WINDOWS_MM).get_ports()` returned the loopMIDI port as expected. 
VMPK was used as a virtual MIDI keyboard, configured to output to the loopMIDI port

## What is still to be done

- MIDI KEY OFF velocity: variable release time based on key-off velocity
- CC/other MIDI message handling (pitch bend, mod wheel, sustain pedal)
- ADSR envelope (decay and sustain stages)
- `--noise`: white noise voice with its own envelope

## Usage

```
pip install sounddevice mido python-rtmidi

python synth.py                           # sawtooth, monophonic, first MIDI port
python synth.py --list-midi               # show available MIDI ports
python synth.py --midi-device "My Kbd"   # connect to a specific port
python synth.py --sine --polyphony       # sine wave, polyphonic
python synth.py --square                 # square wave, monophonic
```

### Windows stup

1. Install Python 3.12 via Scoop: `scoop install python312` then `scoop reset python312`
2. Install [loopMIDI](https://www.tobias-erichsen.de/software/loopmidi.html) as administrator, reboot, then create a port
3. Install [vmpk](https://vmpk.sourceforge.net), set its MIDI output to the loopMIDI port
4. Run the synth pointing at the loopMIDI port:

```
python synth.py --midi-device "loopMIDI Port"
```

5. Play notes in vmpk, computer keyboard keys (Z row and Q row) also trigger notes
