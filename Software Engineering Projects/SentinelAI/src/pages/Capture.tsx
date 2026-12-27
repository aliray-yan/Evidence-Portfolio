import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { Camera, CheckCircle2, FileVideo, LocateFixed, Square, Upload, Video, X } from 'lucide-react';
import { Confirm, ErrorPanel, Notice, PageTitle, Panel, useResource } from '../components';
import { api, ApiError } from '../api';
import { uploadEvidence, type UploadSession } from '../upload';
import { ExistingVideo, TestVideos } from './ExistingVideo';
import { recordedFile } from '../recording';
import { useApp } from '../main';
import { Case, PublicConfig, timecode } from '../types';

export default function Capture() {
  const navigate = useNavigate(),
    { notify } = useApp();
  const [params] = useSearchParams();
  const parent = params.get('parent') || '';
  const { data: parentCase, error: parentError } = useResource<Case>(
    parent ? '/cases/' + encodeURIComponent(parent) : null,
  );
  const parentReady = !parent || (parentCase?.status === 'evidence_requested' && !parentError);
  const [mode, setMode] = useState('upload'),
    [file, setFile] = useState<File | null>(null),
    [consent, setConsent] = useState(false),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(false),
    [progress, setProgress] = useState(0),
    [cameraReady, setCameraReady] = useState(false),
    [previewReady, setPreviewReady] = useState(false),
    [recording, setRecording] = useState(false),
    [starting, setStarting] = useState(false),
    [seconds, setSeconds] = useState(0),
    [coords, setCoords] = useState<{ latitude: number; longitude: number } | null>(null),
    [captured, setCaptured] = useState(''),
    [locating, setLocating] = useState(false),
    [pending, setPending] = useState(false),
    [phase, setPhase] = useState(''),
    [discardOpen, setDiscardOpen] = useState(false);
  const locked = busy || pending;
  const [testRecording, setTestRecording] = useState(false);
  const { data: environment } = useResource<PublicConfig>('/public/config');
  const forceTest = !!environment?.test_uploads;
  const [clearReview, setClearReview] = useState(true);
  const keepsClear = !!environment?.clear_review && clearReview;
  const preview = useRef<HTMLVideoElement>(null),
    stream = useRef<MediaStream | null>(null),
    recorder = useRef<MediaRecorder | null>(null),
    uploadAbort = useRef<AbortController | null>(null),
    transfer = useRef<UploadSession | null>(null),
    metadata = useRef<Record<string, unknown> | null>(null),
    chunks = useRef<Blob[]>([]),
    alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
      if (recorder.current?.state === 'recording') recorder.current.stop();
      stream.current?.getTracks().forEach((t) => t.stop());
      uploadAbort.current?.abort();
    };
  }, []);
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      if (pending) {
        e.preventDefault();
        e.returnValue = '';
      }
    };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [pending]);
  useEffect(() => {
    if (!recording) return;
    const t = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(t);
  }, [recording]);
  useEffect(() => {
    if (seconds >= 120 && recorder.current?.state === 'recording') recorder.current.stop();
  }, [seconds]);
  function choose(next: File | null) {
    setError('');
    setFile(null);
    setCaptured('');
    if (!next) {
      setFile(null);
      return;
    }
    if (!/\.(mp4|webm)$/i.test(next.name)) {
      setError('Choose an MP4 video or WebM browser recording.');
      return;
    }
    if (next.size < 16) {
      setError('This file is empty or incomplete. Choose another video.');
      return;
    }
    if (next.size > 100 * 1024 * 1024) {
      setError('This file exceeds 100 MB. Export a smaller video.');
      return;
    }
    setFile(next);
  }
  async function camera() {
    setError('');
    setPreviewReady(false);
    if (!consent) {
      setError('Confirm consent before activating the camera.');
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
      setError('Camera capture is unavailable in this browser. Use HTTPS or localhost, or upload an MP4.');
      return;
    }
    try {
      stream.current = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: 1280 }, height: { ideal: 720 } },
        audio: false,
      });
      if (!alive.current) {
        stream.current.getTracks().forEach((t) => t.stop());
        return;
      }
      if (preview.current) preview.current.srcObject = stream.current;
      setCameraReady(true);
    } catch (e) {
      setError(
        (e as Error).name === 'NotAllowedError'
          ? 'Camera permission was denied. Allow access in browser settings, then retry.'
          : 'The camera could not start. Check that another app is not using it, or upload an MP4.',
      );
    }
  }
  function closeCamera() {
    if (recorder.current?.state === 'recording') recorder.current.stop();
    stream.current?.getTracks().forEach((t) => t.stop());
    stream.current = null;
    setCameraReady(false);
    setPreviewReady(false);
    setRecording(false);
    setStarting(false);
  }
  function start() {
    setError('');
    if (!stream.current || !consent || starting || recording) return;
    if (!previewReady || !preview.current?.videoWidth || preview.current.readyState < 2) {
      setError('Wait for the camera preview to display video before recording.');
      return;
    }
    chunks.current = [];
    setFile(null);
    setSeconds(0);
    setCaptured(new Date().toISOString());
    const mime = ['video/webm;codecs=vp8', 'video/webm', 'video/mp4'].find((m) => MediaRecorder.isTypeSupported(m));
    if (!mime) {
      setError('No supported recording format. Upload an MP4 instead.');
      return;
    }
    try {
      const r = new MediaRecorder(stream.current, { mimeType: mime });
      recorder.current = r;
      let failed = false;
      r.onstart = () => {
        if (!alive.current) return;
        setStarting(false);
        setCaptured(new Date().toISOString());
        setRecording(true);
      };
      r.ondataavailable = (e) => {
        if (e.data.size) chunks.current.push(e.data);
      };
      r.onerror = () => {
        failed = true;
        setError('Recording failed. Try recording again or choose an existing video.');
        setFile(null);
        setCaptured('');
        closeCamera();
      };
      r.onstop = () => {
        if (!alive.current) return;
        setStarting(false);
        setRecording(false);
        if (failed) return;
        try {
          setFile(recordedFile(chunks.current, mime));
        } catch (e) {
          setFile(null);
          setCaptured('');
          setError((e as Error).message);
        }
      };
      setStarting(true);
      r.start(1000);
    } catch {
      setStarting(false);
      setCaptured('');
      setError('The browser could not start recording. Try again or choose an existing video.');
    }
  }
  function locate() {
    setError('');
    if (!navigator.geolocation) {
      setError('Geolocation is unavailable. Enter a location description instead.');
      return;
    }
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (p) => {
        setCoords({ latitude: p.coords.latitude, longitude: p.coords.longitude });
        setLocating(false);
      },
      () => {
        setError('Location permission was denied or timed out. You can enter a location manually.');
        setLocating(false);
      },
      { timeout: 10000, enableHighAccuracy: false },
    );
  }
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    if (!parentReady) {
      setError('The requested case is unavailable or no longer awaiting evidence.');
      return;
    }
    if (!file || !consent) {
      setError('Choose a recording and confirm consent to continue.');
      return;
    }
    if (!metadata.current) {
      const form = new FormData(e.currentTarget);
      metadata.current = {
        title: form.get('title'),
        category: form.get('category'),
        location: form.get('location') || '',
        consent: true,
        clear_review_consent: keepsClear,
        test_recording: forceTest || testRecording,
        parent_case_id: parent,
        captured_at: captured,
        ...coords,
      };
    }
    const controller = new AbortController();
    uploadAbort.current = controller;
    setError('');
    setBusy(true);
    setPending(true);
    closeCamera();
    try {
      const result = await uploadEvidence(file, metadata.current, {
        signal: controller.signal,
        onProgress: (v) => {
          if (alive.current) setProgress(v);
        },
        onPhase: (v) => {
          if (alive.current) setPhase(v);
        },
        onSession: (v) => {
          transfer.current = v;
        },
      });
      if (!alive.current) return;
      setPending(false);
      notify(
        result.duplicate
          ? 'This recording was already submitted. Opening the existing case.'
          : 'Evidence received and queued for processing.',
      );
      navigate('/cases/' + result.id);
    } catch (e) {
      if (!alive.current) return;
      if (e instanceof ApiError && [413, 415, 422].includes(e.status)) {
        // Sending the same file or details again cannot succeed, so unlock the form instead of offering Resume.
        await discard();
        setError(e.message + ' Correct the details or choose a different video, then submit again.');
      } else {
        setPhase('Upload paused');
        setError(
          (e as Error).name === 'AbortError'
            ? 'Upload paused. Resume when you are ready; received parts stay saved.'
            : (e as Error).message +
                ' Your file and case details are kept here. Resume to continue from the server’s saved position.',
        );
      }
    } finally {
      if (alive.current) setBusy(false);
    }
  }
  async function discard() {
    setBusy(true);
    setError('');
    try {
      if (transfer.current) {
        try {
          await api('/uploads/' + transfer.current.id, { method: 'DELETE' });
        } catch (e) {
          if (!(e instanceof ApiError) || ![404, 410].includes(e.status)) throw e;
        }
      }
      transfer.current = null;
      metadata.current = null;
      setPending(false);
      setProgress(0);
      setPhase('');
      setDiscardOpen(false);
    } catch (e) {
      setError((e as Error).message);
      setDiscardOpen(false);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <PageTitle
        title="Capture & upload"
        description="Preserve an authorized recording and start an evidence-centered review."
      >
        <Link className="button secondary" to="/live">
          <Video size={17} />
          Continuous live camera
        </Link>
      </PageTitle>
      {parent && (
        <Notice>
          <strong>Additional evidence for {parent}.</strong> {parentCase?.title || 'Loading case…'}{' '}
          <Link to={'/cases/' + encodeURIComponent(parent)}>Return to case</Link>
          <p>
            This recording stays linked to the original investigation. It does not replace its history or complete the
            evidence request automatically.
          </p>
        </Notice>
      )}
      {parentError && <ErrorPanel message={parentError} />}
      {forceTest && (
        <Notice>
          <strong>Dedicated test server.</strong> Every upload here is labeled as a test recording, including converted
          phone files. External notifications and cloud reading guides are disabled.
        </Notice>
      )}
      <div className="capture-grid">
        <Panel title="New evidence submission">
          <div className="tabs" role="group" aria-label="Evidence source">
            <button
              aria-pressed={mode === 'upload'}
              className={mode === 'upload' ? 'active' : ''}
              disabled={locked || recording || starting}
              onClick={() => {
                setMode('upload');
                closeCamera();
              }}
            >
              <Upload size={16} />
              Choose existing video
            </button>
            <button
              aria-pressed={mode === 'record'}
              className={mode === 'record' ? 'active' : ''}
              disabled={locked}
              onClick={() => setMode('record')}
            >
              <Camera size={16} />
              Record with camera
            </button>
          </div>
          <form className="capture-form" onSubmit={submit}>
            <label className="consent">
              <input
                type="checkbox"
                checked={consent}
                disabled={locked || recording || starting}
                onChange={(e) => setConsent(e.target.checked)}
              />
              <span>
                I have informed consent from participants and authorization to record and submit this interaction. My
                authorization includes the review option selected on this form.
              </span>
            </label>
            {environment?.clear_review && (
              <label className="consent">
                <input
                  type="checkbox"
                  name="clearReview"
                  checked={clearReview}
                  disabled={locked || recording || starting}
                  onChange={(e) => setClearReview(e.target.checked)}
                />
                <span>
                  I authorize supervisors and administrators to review the clear original, including any recorded sound,
                  for this case. It is encrypted and subject to the case retention period.
                </span>
              </label>
            )}
            {mode === 'upload' ? (
              <>
                <ExistingVideo file={file} locked={locked} choose={choose} />
                <TestVideos />
              </>
            ) : (
              <div className="camera-area">
                <video
                  ref={preview}
                  autoPlay
                  playsInline
                  muted
                  aria-label="Live camera preview"
                  onLoadedData={(e) =>
                    setPreviewReady(e.currentTarget.videoWidth > 0 && e.currentTarget.readyState >= 2)
                  }
                  onEmptied={() => setPreviewReady(false)}
                />
                {!cameraReady && (
                  <div className="camera-placeholder">
                    <Camera size={36} />
                    <span>Camera preview appears after permission is granted</span>
                  </div>
                )}
                <div className="camera-controls">
                  {!cameraReady ? (
                    <button type="button" className="button" onClick={camera} disabled={!consent || locked}>
                      <Camera size={16} />
                      Enable camera
                    </button>
                  ) : (
                    <>
                      {recording ? (
                        <>
                          <span className="recording-state">
                            <span />
                            {timecode(seconds)} · Recording
                          </span>
                          <button type="button" className="button danger" onClick={() => recorder.current?.stop()}>
                            <Square size={15} />
                            Stop recording
                          </button>
                        </>
                      ) : (
                        <button
                          type="button"
                          className="button"
                          onClick={start}
                          disabled={!previewReady || locked || starting}
                        >
                          <Video size={16} />
                          {starting
                            ? 'Starting recorder…'
                            : !previewReady
                              ? 'Preparing camera…'
                              : file
                                ? 'Record again'
                                : 'Start recording'}
                        </button>
                      )}
                      <button type="button" className="button secondary" onClick={closeCamera}>
                        Turn camera off
                      </button>
                    </>
                  )}
                </div>
                {file && !recording && (
                  <p className="recorded-file">
                    <FileVideo size={16} />
                    {captured ? 'Recording ready' : 'Selected video ready'} · {(file.size / 1024 / 1024).toFixed(1)} MB
                  </p>
                )}
              </div>
            )}
            <div className="form-section">
              <h3>Case details</h3>
              <label>
                Recording type
                <select
                  value={forceTest || testRecording ? 'test' : 'recording'}
                  disabled={locked || forceTest}
                  onChange={(e) => setTestRecording(e.target.value === 'test')}
                >
                  <option value="recording">Authorized interaction recording</option>
                  <option value="test">Synthetic or staged test recording</option>
                </select>
              </label>
              <p className="field-help">
                Test recordings remain labeled and cannot send external incident notifications. The supplied test pack
                is also recognized by its file checksum.
              </p>
              <label>
                Case title
                <input
                  name="title"
                  required
                  minLength={5}
                  maxLength={160}
                  placeholder="A brief, neutral description of the interaction"
                  disabled={locked}
                />
              </label>
              <div className="form-grid">
                <label>
                  Category
                  <select name="category" disabled={locked}>
                    <option value="interaction">General interaction</option>
                    <option value="traffic">Traffic / challan</option>
                    <option value="payment">Payment concern</option>
                    <option value="coercion">Coercion concern</option>
                    <option value="officer_safety">Officer safety</option>
                    <option value="violence">Possible violence</option>
                    <option value="weapon">Weapon-like object</option>
                  </select>
                </label>
                <label>
                  Location description <span className="optional">Optional</span>
                  <input name="location" maxLength={200} placeholder="City, area or intersection" disabled={locked} />
                </label>
              </div>
              <div className="location-choice">
                <button
                  type="button"
                  className="button secondary"
                  onClick={locate}
                  disabled={locked || locating || !!coords}
                >
                  <LocateFixed size={16} />
                  {locating ? 'Locating…' : coords ? 'Location attached' : 'Attach current submission location'}
                </button>
                {coords ? (
                  <button type="button" className="text-link" disabled={locked} onClick={() => setCoords(null)}>
                    Remove location
                  </button>
                ) : (
                  <span>Optional: this is your location now, not necessarily where an older video was recorded.</span>
                )}
              </div>
            </div>
            {error && <ErrorPanel message={error} />}
            <Notice>
              <strong>Privacy is part of processing.</strong>{' '}
              {keepsClear
                ? 'Supervisors and administrators can play the clear original, which stays encrypted for the case retention period. Everyone else sees a fully blurred, silent copy.'
                : 'The review copy will be fully blurred and silent. The encrypted original is removed after successful processing. Failed sources remain quarantined until retention is run.'}
            </Notice>
            {pending && (
              <div className="upload-progress" role="status">
                <div>
                  <strong>{phase}</strong>
                  <span>{progress}%</span>
                </div>
                <progress aria-label="Video received by server" max="100" value={progress} />
                <p>
                  Progress shows bytes saved by the server. Encrypted parts expire 24 hours after starting. Keep this
                  page open to resume with your selected file.
                </p>
              </div>
            )}
            <div className="form-actions">
              {busy ? (
                <button type="button" className="button secondary" onClick={() => uploadAbort.current?.abort()}>
                  <X size={16} />
                  Pause upload
                </button>
              ) : pending ? (
                <button type="button" className="button secondary" onClick={() => setDiscardOpen(true)}>
                  Discard transfer
                </button>
              ) : (
                <span className="field-help">Submission and subsequent access are audited.</span>
              )}
              <button className="button" disabled={busy || !file || !consent || recording || !parentReady}>
                <Upload size={16} />
                {busy ? 'Submitting…' : pending ? 'Resume upload' : 'Submit evidence'}
              </button>
            </div>
          </form>
        </Panel>
        <aside aria-label="Submission guidance">
          <Panel title="What happens next">
            <ol className="capture-steps">
              {[
                ['Receive & validate', 'The server checks the container, duration and dimensions.'],
                ['Protect the recording', 'A blurred, silent review copy is produced.'],
                [
                  'Analyze available signals',
                  'Configured vision models compare video frames. No voice, transcript or conversation analysis is performed.',
                ],
                ['Bring evidence together', 'Timestamped artifacts and a traceable summary join the case.'],
                ['Human review', 'An authorized reviewer assesses context and records a reasoned decision.'],
              ].map(([title, text], i) => (
                <li key={title}>
                  <span>{i + 1}</span>
                  <div>
                    <strong>{title}</strong>
                    <p>{text}</p>
                  </div>
                </li>
              ))}
            </ol>
          </Panel>
          <div className="capture-advice">
            <ShieldCheckIcon />
            <h3>Record responsibly</h3>
            <p>
              Use consent-based role-play for demonstrations. Do not record real interactions without institutional
              authorization.
            </p>
            <p>
              For urgent danger, use your established emergency procedure. SentinelAI does not call or dispatch
              emergency services.
            </p>
          </div>
        </aside>
      </div>
      <Confirm
        open={discardOpen}
        title="Discard the saved upload parts?"
        onClose={() => setDiscardOpen(false)}
        onConfirm={discard}
        busy={busy}
        label="Discard transfer"
      >
        <p>
          This removes the incomplete transfer from the server. Your selected file stays available here for a new
          submission.
        </p>
      </Confirm>
    </>
  );
}
function ShieldCheckIcon() {
  return <CheckCircle2 size={24} />;
}
