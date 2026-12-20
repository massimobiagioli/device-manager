import { useCallback, useEffect, useMemo, useRef, useState, type ChangeEvent } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  ApiError,
  apiErrorMessage,
  compileSimulatorFirmware,
  downloadSimulatorProjectPackage,
  flashSimulatorDevice,
  getDevice,
  getSimulatorAssistantStatus,
  getSimulatorTemplates,
  listCommands,
  listMessages,
  listSimulatorDevices,
  promoteSimulatorDevice,
  proposeSimulatorAssistant,
  simulatorIngest,
} from '../api';
import { ActionMenu } from '../components/ActionMenu';
import { CommandStatusBadge } from '../components/Badges';
import { CloseIcon, DevicesIcon, RefreshIcon } from '../components/Icons';
import { ToggleSwitch } from '../components/ToggleSwitch';
import { formatDate, hardwareLabel, messageKindLabel, messageOutcomeLabel, payloadPreview } from '../lib/format';
import type { CommandDetail, DeviceDetail, MessageItem } from '../types';
import { CircuitCanvas } from '../simulator/CircuitCanvas';
import { FlashWizard } from '../simulator/FlashWizard';
import { PlaybookPanel } from '../simulator/PlaybookPanel';
import { SimRunPanel, type SimulationSessionState } from '../simulator/SimRunPanel';
import { RobotFileYamlEditor } from '../simulator/RobotFileYamlEditor';
import {
  MAX_PROJECT_BUNDLE_BYTES,
  buildProjectPackageRequest,
  importProjectBundle,
} from '../simulator/projectBundle';
import { SimulatorCodeEditor } from '../simulator/SimulatorCodeEditor';
import { VirtualDeviceCreateForm } from '../simulator/VirtualDeviceCreateForm';
import {
  generateDeviceCodeSuggestion,
  validateVirtualDeviceFields,
  type VirtualDeviceFieldErrors,
} from '../simulator/virtualDevice';
import {
  createDefaultProject,
  defaultStarterCircuit,
  migrateLegacyStarterCircuit,
  normalizeCircuitState,
  simulateCircuit,
  syncBoardComponent,
  validateProjectShape,
} from '../simulator/circuit';
import {
  BROKER_EVENT_FORMAT,
  BROKER_HOST,
  BROKER_PORT,
  BROKER_TOPIC,
  DEFAULT_ACTIVE_FILE,
  FILE_DESCRIPTIONS,
  PROJECT_FILE_NAMES,
  READ_ONLY_FILES,
  composeFirmwareSource,
  deriveProjectFiles,
  normalizeProjectFiles,
  type ProjectFileName,
} from '../simulator/files';
import {
  buildRobotfileHeader,
  robotfileYamlFromHeader,
  validateRobotfileYaml,
  type RobotfileYamlError,
} from '../simulator/robotfileYaml';
import type {
  SimulatorAssistantResponse,
  SimulatorAssistantStatus,
  SimulatorCompileResult,
  SimulatorDevice,
  SimulatorFlashResponse,
  SimulatorProject,
  SimulatorTemplate,
} from '../simulator/types';

const STORAGE_KEY = 'device-manager.simulator.project.v1';

function formatSimElapsed(ms: number): string {
  const totalSeconds = Math.max(0, Math.floor(ms / 1000));
  return `${String(Math.floor(totalSeconds / 60)).padStart(2, '0')}:${String(totalSeconds % 60).padStart(2, '0')}`;
}

type StoredRecovery = 'legacy' | 'invalid' | null;

function clearStoredProject(): void {
  try {
    window.localStorage.removeItem(STORAGE_KEY);
  } catch {
    // Storage is optional (private mode/quota); the backend remains authoritative.
  }
}

function readStoredProject(): {
  project: SimulatorProject | null;
  recovered: StoredRecovery;
} {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) {
      return { project: null, recovered: null };
    }
    const parsed: unknown = JSON.parse(raw);
    if (
      parsed &&
      typeof parsed === 'object' &&
      typeof (parsed as Record<string, unknown>).language === 'string' &&
      (parsed as Record<string, unknown>).language !== 'c'
    ) {
      clearStoredProject();
      return { project: null, recovered: 'legacy' };
    }
    if (!validateProjectShape(parsed)) {
      clearStoredProject();
      return { project: null, recovered: 'invalid' };
    }
    return {
      project: { ...parsed, ...normalizeCircuitState(parsed) },
      recovered: null,
    };
  } catch {
    clearStoredProject();
    return { project: null, recovered: 'invalid' };
  }
}

function cleanProjectForTemplate(template?: SimulatorTemplate): SimulatorProject {
  const clean = createDefaultProject(template);
  if (!template) {
    return clean;
  }
  const files = deriveProjectFiles(
    template.code,
    template.hardware,
    template.firmware_version,
  );
  return {
    ...clean,
    code: composeFirmwareSource(files),
    files,
    components: syncBoardComponent(clean, template.hardware).components,
  };
}

function saveStoredProject(project: SimulatorProject): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(project));
  } catch {
    // Storage is optional (private mode/quota); the backend remains authoritative.
  }
}

function yamlEditorStateFromFiles(files: Record<string, string> | undefined): {
  yaml: string;
  error: RobotfileYamlError | null;
} {
  return robotfileYamlFromHeader(files?.['robotfile.h'] ?? '');
}

export function SimulatorPage() {
  const [searchParams] = useSearchParams();
  const requestedVirtualId = searchParams.get('virtual');
  const [templates, setTemplates] = useState<SimulatorTemplate[]>([]);
  const [simDevices, setSimDevices] = useState<SimulatorDevice[]>([]);
  const [project, setProject] = useState<SimulatorProject>(() => createDefaultProject());
  const [loading, setLoading] = useState(true);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [storageNotice, setStorageNotice] = useState<string | null>(null);
  const [activeFile, setActiveFile] = useState<ProjectFileName>(DEFAULT_ACTIVE_FILE);
  const [yamlText, setYamlText] = useState('');
  const [yamlError, setYamlError] = useState<RobotfileYamlError | null>(null);
  const [compiling, setCompiling] = useState(false);
  const [compileResult, setCompileResult] = useState<SimulatorCompileResult | null>(null);
  const [compileError, setCompileError] = useState<string | null>(null);
  const [flashOpen, setFlashOpen] = useState(false);
  const [playbookOpen, setPlaybookOpen] = useState(false);
  const [bundleBusy, setBundleBusy] = useState(false);
  const [exportBusy, setExportBusy] = useState(false);
  const [bundleNotice, setBundleNotice] = useState<{
    kind: 'success' | 'error';
    text: string;
  } | null>(null);
  const [virtualBusy, setVirtualBusy] = useState(false);
  const [virtualError, setVirtualError] = useState<string | null>(null);
  const [virtualMessage, setVirtualMessage] = useState<string | null>(null);
  const [deviceName, setDeviceName] = useState('');
  const [deviceCode, setDeviceCode] = useState('');
  const [deviceErrors, setDeviceErrors] = useState<VirtualDeviceFieldErrors>({});
  const [deviceDetail, setDeviceDetail] = useState<DeviceDetail | null>(null);
  const [commands, setCommands] = useState<CommandDetail[]>([]);
  const [messages, setMessages] = useState<MessageItem[]>([]);
  const [temperature, setTemperature] = useState('24.5');
  const [relayOn, setRelayOn] = useState(false);
  const [assistantStatus, setAssistantStatus] = useState<SimulatorAssistantStatus | null>(
    null,
  );
  const [assistantPrompt, setAssistantPrompt] = useState('');
  const [assistantFiles, setAssistantFiles] = useState<File[]>([]);
  const [assistantBusy, setAssistantBusy] = useState(false);
  const [assistantError, setAssistantError] = useState<string | null>(null);
  const [assistantResult, setAssistantResult] =
    useState<SimulatorAssistantResponse | null>(null);
  const [assistantApplied, setAssistantApplied] = useState<string | null>(null);
  const assistantFileRef = useRef<HTMLInputElement>(null);
  const projectImportInputRef = useRef<HTMLInputElement>(null);
  const [sessionState, setSessionState] = useState<SimulationSessionState>('idle');
  const [elapsedMs, setElapsedMs] = useState(0);
  const [sessionNotice, setSessionNotice] = useState<string | null>(null);
  const [runBusy, setRunBusy] = useState(false);
  const [runAlert, setRunAlert] = useState<string | null>(null);
  const [problemsOpen, setProblemsOpen] = useState(false);
  const [consoleOpen, setConsoleOpen] = useState(false);
  const [consoleAutoOpen, setConsoleAutoOpen] = useState(true);
  const [consoleLines, setConsoleLines] = useState<string[]>([]);
  const elapsedRef = useRef(0);
  const startedAtRef = useRef<number | null>(null);
  const problemsRef = useRef<HTMLElement>(null);
  const firstProblemRef = useRef<HTMLLIElement>(null);
  const runActionRef = useRef<() => void>(() => undefined);
  const stopActionRef = useRef<() => void>(() => undefined);

  const selectedTemplate = templates.find(
    (item) =>
      item.hardware === project.hardware && item.firmware_version === project.firmwareVersion,
  );
  const hardwareCodes = useMemo(
    () => [...new Set(templates.map((item) => item.hardware))],
    [templates],
  );
  const activeSim = project.virtualDeviceId
    ? simDevices.find((device) => device.id === project.virtualDeviceId) || null
    : null;
  const projectFiles = useMemo(
    () =>
      normalizeProjectFiles(
        project.files,
        project.code,
        project.hardware,
        project.firmwareVersion,
      ),
    [project.code, project.files, project.firmwareVersion, project.hardware],
  );

  const sessionActive = sessionState !== 'idle';
  const hasBlockingProblems = Boolean(
    compileResult && !compileResult.success && compileResult.diagnostics.length > 0,
  );
  const yamlBlockedMessage = yamlError
    ? `Correggi l’errore YAML del RobotFile (riga ${yamlError.line}, colonna ${yamlError.column}) prima di avviare la simulazione.`
    : null;
  const blockedReason = !project.code.trim()
    ? 'Scrivi il firmware nel progetto prima di avviare la simulazione'
    : yamlBlockedMessage
      ? yamlBlockedMessage
      : hasBlockingProblems
        ? 'Correggi i problemi bloccanti'
        : null;

  const loadData = useCallback(async () => {
    const storedResult = readStoredProject();
    setLoading(true);
    setError(null);
    setStorageNotice(null);
    try {
      const [templateResponse, deviceResponse, statusResponse] = await Promise.all([
        getSimulatorTemplates(),
        listSimulatorDevices(),
        getSimulatorAssistantStatus().catch(() => null),
      ]);
      setTemplates(templateResponse.items);
      setSimDevices(deviceResponse.items);
      setAssistantStatus(statusResponse);
      let next = storedResult.project;
      let recovery = storedResult.recovered;
      if (requestedVirtualId) {
        const requested = deviceResponse.items.find((item) => item.id === requestedVirtualId);
        if (requested) {
          const targetTemplate = templateResponse.items.find(
            (item) =>
              item.hardware === requested.hardware &&
              item.firmware_version === requested.firmware_version,
          );
          if ((requested.language as string) !== 'c' || !targetTemplate) {
            next = cleanProjectForTemplate(targetTemplate || templateResponse.items[0]);
            setStorageNotice(
              'Il virtual device richiesto usa un formato non più supportato: progetto rigenerato automaticamente dal template attivo.',
            );
            recovery = null;
          } else {
            const files = deriveProjectFiles(
              requested.code,
              requested.hardware,
              requested.firmware_version,
            );
            next = {
              name: requested.name,
              hardware: requested.hardware,
              firmwareVersion: requested.firmware_version,
              language: 'c',
              code: composeFirmwareSource(files),
              files,
              ...normalizeCircuitState({
                components: requested.circuit?.components || [],
                wires: requested.circuit?.wires || [],
              }),
              virtualDeviceId: requested.id,
            };
            recovery = null;
          }
        } else {
          setVirtualError('Virtual device richiesto non trovato.');
        }
      }
      const matchingTemplate = next
        ? templateResponse.items.find(
            (item) =>
              item.hardware === next?.hardware &&
              item.firmware_version === next?.firmwareVersion,
          )
        : undefined;
      if (next && templateResponse.items.length > 0 && !matchingTemplate) {
        clearStoredProject();
        next = null;
        recovery = 'invalid';
      }
      if (!next) {
        const target = templateResponse.items[0];
        next = cleanProjectForTemplate(target);
        if (recovery) {
          const templateLabel = target
            ? ` ${target.hardware} ${target.firmware_version} (${target.language === 'c' ? 'C bare-metal' : target.language})`
            : '';
          setStorageNotice(
            recovery === 'legacy'
              ? `Il progetto locale precedente usava un linguaggio non più supportato ed è stato rigenerato automaticamente dal template attivo${templateLabel}.`
              : `Il progetto locale precedente non era valido ed è stato rigenerato automaticamente dal template attivo${templateLabel}.`,
          );
        }
      }
      const storedVirtualDeviceId = next.virtualDeviceId;
      if (
        storedVirtualDeviceId &&
        !deviceResponse.items.some((d) => d.id === storedVirtualDeviceId)
      ) {
        next = { ...next, virtualDeviceId: null };
      }
      if (!next.code && matchingTemplate) {
        next = {
          ...next,
          hardware: matchingTemplate.hardware,
          firmwareVersion: matchingTemplate.firmware_version,
          language: matchingTemplate.language,
          code: matchingTemplate.code,
          files: deriveProjectFiles(
            matchingTemplate.code,
            matchingTemplate.hardware,
            matchingTemplate.firmware_version,
          ),
          components: syncBoardComponent(next, matchingTemplate.hardware).components,
        };
      } else if (next.files) {
        const normalizedFiles = normalizeProjectFiles(
          next.files,
          next.code,
          next.hardware,
          next.firmwareVersion,
        );
        next = { ...next, files: normalizedFiles, code: composeFirmwareSource(normalizedFiles) };
      } else {
        next = {
          ...next,
          files: normalizeProjectFiles(
            undefined,
            next.code,
            next.hardware,
            next.firmwareVersion,
          ),
        };
      }
      const initialYamlState = yamlEditorStateFromFiles(next.files);
      setYamlText(initialYamlState.yaml);
      setYamlError(initialYamlState.error);
      const migratedCircuit = migrateLegacyStarterCircuit({
        components: next.components,
        wires: next.wires,
      });
      next = {
        ...next,
        components: migratedCircuit.components,
        wires: migratedCircuit.wires,
      };
      setActiveFile(DEFAULT_ACTIVE_FILE);
      setProject(next);
      setDeviceErrors({});
      if (next.virtualDeviceId) {
        setDeviceName('');
        setDeviceCode('');
      } else {
        setDeviceName(next.name || 'Progetto simulatore');
        setDeviceCode(generateDeviceCodeSuggestion());
      }
      setLoaded(true);
    } catch (err) {
      setError(apiErrorMessage(err, 'Errore nel caricamento del simulatore.'));
    } finally {
      setLoading(false);
    }
  }, [requestedVirtualId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  useEffect(() => {
    if (loaded) {
      saveStoredProject(project);
    }
  }, [loaded, project]);

  function updateProject(patch: Partial<SimulatorProject>) {
    const affectsCompile =
      patch.code !== undefined ||
      patch.hardware !== undefined ||
      patch.firmwareVersion !== undefined ||
      patch.language !== undefined;
    if (affectsCompile) {
      setCompileResult(null);
      setCompileError(null);
    }
    setProject((previous) => ({ ...previous, ...patch }));
  }

  function handleCircuitChange(circuit: {
    components: SimulatorProject['components'];
    wires: SimulatorProject['wires'];
  }) {
    if (sessionState === 'idle') {
      setCompileResult(null);
      setCompileError(null);
      setRunAlert(null);
    }
    if (sessionState === 'running') {
      const elapsed = formatSimElapsed(elapsedRef.current);
      const before = simulateCircuit({
        components: project.components,
        wires: project.wires,
      });
      const after = simulateCircuit(circuit);
      const lines: string[] = [];
      for (const component of circuit.components) {
        if (component.kind !== 'led') {
          continue;
        }
        const wasLit = Boolean(before.litLeds[component.id]);
        const isLit = Boolean(after.litLeds[component.id]);
        if (wasLit !== isLit) {
          const payload = BROKER_EVENT_FORMAT.replace('%d', isLit ? '1' : '0');
          lines.push(
            `[${elapsed}] Invio messaggio al broker MQTT → topic "${BROKER_TOPIC}"`,
            `[${elapsed}] MQTT PUBLISH → payload: "${payload}"`,
          );
        }
      }
      if (lines.length > 0) {
        setConsoleLines((previous) => [...previous.slice(-30), ...lines]);
      }
    }
    setProject((previous) => ({
      ...previous,
      components: circuit.components,
      wires: circuit.wires,
    }));
  }

  function handleTemplateChange(templateId: string) {
    const template = templates.find((item) => item.id === templateId);
    if (!template) {
      return;
    }
    const wasBound = Boolean(project.virtualDeviceId);
    setCompileResult(null);
    setCompileError(null);
    setActiveFile(DEFAULT_ACTIVE_FILE);
    const files = deriveProjectFiles(
      template.code,
      template.hardware,
      template.firmware_version,
    );
    const templateYamlState = yamlEditorStateFromFiles(files);
    setYamlText(templateYamlState.yaml);
    setYamlError(templateYamlState.error);
    setProject((previous) => ({
      ...previous,
      hardware: template.hardware,
      firmwareVersion: template.firmware_version,
      language: template.language,
      code: composeFirmwareSource(files),
      files,
      virtualDeviceId: wasBound ? null : previous.virtualDeviceId,
      components: syncBoardComponent(previous, template.hardware).components,
    }));
    if (wasBound) {
      setDeviceName(project.name || 'Progetto simulatore');
      setDeviceCode(generateDeviceCodeSuggestion());
      setDeviceErrors({});
      setVirtualError(null);
      setVirtualMessage(
        'Template modificato: il progetto non è più collegato al dispositivo virtuale precedente. Crea un nuovo dispositivo virtuale per registrare le proprietà aggiornate.',
      );
    }
  }

  function handleFileChange(name: ProjectFileName, content: string) {
    if (
      sessionState !== 'idle' ||
      READ_ONLY_FILES.has(name) ||
      project.language !== 'c'
    ) {
      return;
    }
    setCompileResult(null);
    setCompileError(null);
    setProject((previous) => {
      const currentFiles = normalizeProjectFiles(
        previous.files,
        previous.code,
        previous.hardware,
        previous.firmwareVersion,
      );
      const files = { ...currentFiles, [name]: content };
      return { ...previous, files, code: composeFirmwareSource(files) };
    });
  }

  function handleYamlChange(nextText: string) {
    if (sessionState !== 'idle' || project.language !== 'c') {
      return;
    }
    setYamlText(nextText);
    setCompileResult(null);
    setCompileError(null);
    setRunAlert(null);
    const validation = validateRobotfileYaml(nextText);
    if (!validation.valid) {
      setYamlError({
        line: validation.line,
        column: validation.column,
        message: validation.message,
      });
      return;
    }
    setYamlError(null);
    const header = buildRobotfileHeader(nextText);
    setProject((previous) => {
      const currentFiles = normalizeProjectFiles(
        previous.files,
        previous.code,
        previous.hardware,
        previous.firmwareVersion,
      );
      const files = { ...currentFiles, 'robotfile.h': header };
      return { ...previous, files, code: composeFirmwareSource(files) };
    });
  }

  async function handleAssistantSubmit() {
    const text = assistantPrompt.trim();
    if (!text || assistantBusy) {
      setAssistantError('Scrivi una richiesta per l’assistente.');
      return;
    }
    if (!assistantStatus?.ready) {
      return;
    }
    setAssistantBusy(true);
    setAssistantError(null);
    setAssistantApplied(null);
    try {
      const form = new FormData();
      form.append('prompt', text);
      form.append(
        'project',
        JSON.stringify({
          name: project.name,
          hardware: project.hardware,
          firmwareVersion: project.firmwareVersion,
          language: project.language,
          code: project.code,
          components: project.components,
          wires: project.wires,
        }),
      );
      for (const file of assistantFiles) {
        form.append('file', file, file.name);
      }
      const response = await proposeSimulatorAssistant(form);
      setAssistantResult(response);
    } catch (err) {
      setAssistantResult(null);
      setAssistantError(
        apiErrorMessage(err, 'Impossibile ottenere una proposta dall’assistente.'),
      );
    } finally {
      setAssistantBusy(false);
    }
  }

  function handleAssistantFilesSelected(selected: File[]) {
    if (selected.length > 3) {
      setAssistantError('Puoi allegare al massimo 3 file per richiesta.');
      setAssistantFiles(selected.slice(0, 3));
      return;
    }
    setAssistantFiles(selected);
  }

  function removeAssistantFile(index: number) {
    setAssistantFiles((previous) => previous.filter((_, itemIndex) => itemIndex !== index));
    if (assistantFileRef.current) {
      assistantFileRef.current.value = '';
    }
  }

  function clearAssistantFiles() {
    setAssistantFiles([]);
    if (assistantFileRef.current) {
      assistantFileRef.current.value = '';
    }
  }

  function applyAssistantProposal() {
    if (!assistantResult) {
      return;
    }
    const proposal = assistantResult.proposal;
    const normalized = normalizeCircuitState(proposal.circuit);
    const hadVirtualDevice = Boolean(project.virtualDeviceId);
    const files = deriveProjectFiles(
      proposal.code,
      proposal.hardware,
      proposal.firmware_version,
      project.files,
    );
    const proposalYamlState = yamlEditorStateFromFiles(files);
    setYamlText(proposalYamlState.yaml);
    setYamlError(proposalYamlState.error);
    setActiveFile(DEFAULT_ACTIVE_FILE);
    setProject((previous) => ({
      ...previous,
      name: proposal.name,
      hardware: proposal.hardware,
      firmwareVersion: proposal.firmware_version,
      language: proposal.language,
      code: composeFirmwareSource(files),
      files,
      components: normalized.components,
      wires: normalized.wires,
      virtualDeviceId: null,
    }));
    setCompileResult(null);
    setCompileError(null);
    setAssistantResult(null);
    setAssistantError(null);
    setDeviceName(proposal.name);
    setDeviceCode(generateDeviceCodeSuggestion());
    setDeviceErrors({});
    setVirtualError(null);
    setVirtualMessage(null);
    setAssistantApplied(
      hadVirtualDevice
        ? 'Proposta applicata al progetto. Il collegamento al dispositivo virtuale precedente è stato rimosso: crea un nuovo dispositivo virtuale con il progetto aggiornato.'
        : 'Proposta applicata al progetto. Rivedi circuito e firmware, poi compila o crea il dispositivo virtuale.',
    );
  }

  const compileProject = useCallback(async (): Promise<SimulatorCompileResult> => {
    setCompiling(true);
    setCompileError(null);
    try {
      const result = await compileSimulatorFirmware({
        hardware: project.hardware,
        firmware_version: project.firmwareVersion,
        language: project.language,
        code: project.code,
        circuit: { components: project.components, wires: project.wires },
      });
      setCompileResult(result);
      if (result.success) {
        setRunAlert(null);
      }
      return result;
    } catch (err) {
      setCompileResult(null);
      throw err;
    } finally {
      setCompiling(false);
    }
  }, [
    project.code,
    project.components,
    project.firmwareVersion,
    project.hardware,
    project.language,
    project.wires,
  ]);

  function handleCompileClick() {
    if (sessionState !== 'idle') {
      return;
    }
    if (yamlError) {
      focusYamlError();
      return;
    }
    void compileProject().catch((err: unknown) => {
      setCompileError(apiErrorMessage(err, 'Compilazione firmware non riuscita.'));
    });
  }

  function focusFirstProblem() {
    window.requestAnimationFrame(() => {
      const target = firstProblemRef.current || problemsRef.current;
      target?.focus();
    });
  }

  function focusYamlError() {
    setActiveFile('robotfile.h');
    window.requestAnimationFrame(() => {
      document.getElementById('sim-yaml-error')?.focus();
    });
  }

  function announceSession(message: string) {
    setSessionNotice(message);
  }

  function startTimerFromZero() {
    startedAtRef.current = Date.now();
    elapsedRef.current = 0;
    setElapsedMs(0);
  }

  function stopSessionTimer() {
    startedAtRef.current = null;
    elapsedRef.current = 0;
    setElapsedMs(0);
  }

  function resetSimulatedState() {
    setRelayOn(false);
    setProject((previous) => ({
      ...previous,
      components: previous.components.map((component) =>
        component.kind === 'pushbutton' ? { ...component, pressed: false } : component,
      ),
    }));
  }

  function brokerBootConsoleLines(
    artifactId: string | null | undefined,
    sizeBytes: number | undefined,
  ): string[] {
    const clientId = `sim-${project.hardware.toLowerCase()}`;
    return [
      `[00:00] Simulazione avviata · ${project.hardware} ${project.firmwareVersion}`,
      `[00:00] Firmware caricato: ${artifactId ?? 'virtuale'} · ${sizeBytes ?? 0} byte`,
      `[00:00] MQTT: connessione a mqtt broker ${BROKER_HOST}:${BROKER_PORT} (TLS)...`,
      `[00:00] MQTT: connesso a mqtt broker ${BROKER_HOST}:${BROKER_PORT} (TLS) · client ${clientId}`,
      `[00:00] Circuito pronto · LED spento · clicca il pulsante per inviare l’evento al broker`,
    ];
  }

  async function handleRun() {
    if (sessionState === 'running' || runBusy) {
      return;
    }
    if (sessionState === 'paused') {
      startedAtRef.current = Date.now() - elapsedRef.current;
      setSessionState('running');
      setRunAlert(null);
      announceSession('Simulazione ripresa');
      return;
    }
    if (yamlError) {
      const message =
        yamlBlockedMessage ||
        'Correggi l’errore YAML del RobotFile prima di avviare la simulazione.';
      setRunAlert(message);
      announceSession(message);
      focusYamlError();
      return;
    }
    if (blockedReason) {
      setProblemsOpen(true);
      announceSession(blockedReason);
      focusFirstProblem();
      return;
    }
    setRunBusy(true);
    setRunAlert(null);
    try {
      let result = compileResult;
      if (!result || !result.success) {
        result = await compileProject();
      }
      if (!result.success) {
        const message =
          'Compilazione non riuscita: correggi i problemi bloccanti prima di avviare la simulazione.';
        setRunAlert(message);
        announceSession(message);
        setProblemsOpen(true);
        window.requestAnimationFrame(() => focusFirstProblem());
        return;
      }
      resetSimulatedState();
      startTimerFromZero();
      setSessionState('running');
      setRunAlert(null);
      if (consoleAutoOpen) {
        setConsoleOpen(true);
      }
      setConsoleLines(brokerBootConsoleLines(result.artifact_id, result.size_bytes));
      announceSession('Simulazione avviata');
    } catch (err) {
      const message = apiErrorMessage(err, 'Avvio simulazione non riuscito.');
      setRunAlert(message);
      announceSession(message);
      setProblemsOpen(true);
      window.requestAnimationFrame(() => focusFirstProblem());
    } finally {
      setRunBusy(false);
    }
  }

  function handleStop() {
    if (sessionState === 'idle') {
      return;
    }
    stopSessionTimer();
    setSessionState('idle');
    resetSimulatedState();
    setCompileResult(null);
    setCompileError(null);
    setConsoleLines([]);
    setRunAlert(null);
    announceSession('Simulazione arrestata');
  }

  function handlePauseToggle() {
    if (sessionState === 'running') {
      if (startedAtRef.current !== null) {
        elapsedRef.current = Date.now() - startedAtRef.current;
      }
      setElapsedMs(elapsedRef.current);
      startedAtRef.current = null;
      setSessionState('paused');
      announceSession('Simulazione in pausa');
      return;
    }
    if (sessionState === 'paused') {
      startedAtRef.current = Date.now() - elapsedRef.current;
      setSessionState('running');
      announceSession('Simulazione ripresa');
    }
  }

  function handleSessionReset() {
    if (sessionState === 'idle') {
      return;
    }
    resetSimulatedState();
    startedAtRef.current = Date.now();
    elapsedRef.current = 0;
    setElapsedMs(0);
    setSessionState('running');
    setRunAlert(null);
    setConsoleLines([
      `[00:00] Simulazione ripristinata · tempo 00:00`,
      ...brokerBootConsoleLines(
        compileResult?.artifact_id,
        compileResult?.size_bytes,
      ),
    ]);
    announceSession('Simulazione ripristinata');
  }

  runActionRef.current = () => {
    void handleRun();
  };
  stopActionRef.current = handleStop;

  useEffect(() => {
    if (sessionState !== 'running') {
      return;
    }
    const tick = () => {
      if (startedAtRef.current === null) {
        return;
      }
      const next = Math.max(0, Date.now() - startedAtRef.current);
      elapsedRef.current = next;
      setElapsedMs(next);
    };
    tick();
    const timer = window.setInterval(tick, 250);
    return () => window.clearInterval(timer);
  }, [sessionState]);

  useEffect(() => {
    if (!sessionNotice) {
      return;
    }
    const timer = window.setTimeout(() => setSessionNotice(null), 4000);
    return () => window.clearTimeout(timer);
  }, [sessionNotice]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
        if (event.repeat) {
          return;
        }
        event.preventDefault();
        if (event.shiftKey) {
          stopActionRef.current();
        } else {
          runActionRef.current();
        }
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const promoteProject = useCallback(
    async (input: { name: string; hardware_uid: string }): Promise<SimulatorDevice> => {
      if (yamlError) {
        throw new Error(
          yamlBlockedMessage ||
            'Correggi l’errore YAML del RobotFile prima di creare il dispositivo virtuale.',
        );
      }
      const created = await promoteSimulatorDevice({
        name: input.name.trim(),
        hardware_uid: input.hardware_uid.trim(),
        hardware: project.hardware,
        firmware_version: project.firmwareVersion,
        language: project.language,
        code: project.code,
        circuit: { components: project.components, wires: project.wires },
      });
      setSimDevices((previous) => [
        created,
        ...previous.filter((item) => item.id !== created.id),
      ]);
      setProject((previous) => ({
        ...previous,
        name: created.name,
        virtualDeviceId: created.id,
      }));
      setDeviceName(created.name);
      setDeviceCode(created.hardware_uid);
      setDeviceErrors({});
      return created;
    },
    [project, yamlBlockedMessage, yamlError],
  );

  async function handleCreateVirtualDevice() {
    if (yamlError) {
      const message =
        yamlBlockedMessage ||
        'Correggi l’errore YAML del RobotFile prima di creare il dispositivo virtuale.';
      setVirtualError(message);
      setVirtualMessage(null);
      focusYamlError();
      return;
    }
    const errors = validateVirtualDeviceFields(deviceName, deviceCode);
    setDeviceErrors(errors);
    if (Object.keys(errors).length > 0) {
      setVirtualError(null);
      return;
    }
    setVirtualBusy(true);
    setVirtualError(null);
    setVirtualMessage(null);
    try {
      const created = await promoteProject({ name: deviceName, hardware_uid: deviceCode });
      setVirtualMessage(`Dispositivo virtuale creato: ${created.name} (${created.hardware_uid}).`);
    } catch (err) {
      const message = apiErrorMessage(
        err,
        'Creazione del dispositivo virtuale non riuscita.',
      );
      if (
        err instanceof ApiError &&
        (err.code === 'device_code_conflict' || err.code === 'invalid_device_code')
      ) {
        setDeviceErrors({ code: message });
      } else {
        setVirtualError(message);
      }
    } finally {
      setVirtualBusy(false);
    }
  }

  function handleUnbindVirtualDevice() {
    const previous = activeSim;
    setProject((prev) => ({ ...prev, virtualDeviceId: null }));
    setDeviceDetail(null);
    setCommands([]);
    setMessages([]);
    setDeviceName(project.name || 'Progetto simulatore');
    setDeviceCode(generateDeviceCodeSuggestion());
    setDeviceErrors({});
    setVirtualError(null);
    setVirtualMessage(
      previous
        ? `Dispositivo virtuale ${previous.name} sganciato dal progetto. Crea un nuovo dispositivo virtuale per registrare le proprietà aggiornate.`
        : null,
    );
  }

  async function handleExportProject() {
    if (sessionActive || bundleBusy || exportBusy) {
      return;
    }
    if (yamlError) {
      setBundleNotice({
        kind: 'error',
        text: `Esporta progetto non riuscito: correggi l’errore YAML a riga ${yamlError.line}, colonna ${yamlError.column}.`,
      });
      return;
    }
    setExportBusy(true);
    setBundleNotice(null);
    try {
      const request = buildProjectPackageRequest({
        ...project,
        files: projectFiles,
      });
      const { blob, filename } = await downloadSimulatorProjectPackage(
        request.payload,
        request.filename,
      );
      const canObjectUrl = typeof URL.createObjectURL === 'function';
      const url = canObjectUrl ? URL.createObjectURL(blob) : '';
      const anchor = document.createElement('a');
      anchor.href = url || 'data:application/zip;base64,';
      anchor.download = filename;
      anchor.rel = 'noopener';
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      if (canObjectUrl) {
        window.setTimeout(() => URL.revokeObjectURL(url), 0);
      }
      setBundleNotice({
        kind: 'success',
        text: `Progetto esportato: ${filename} · stesso pacchetto del Boilerplate firmware · apri la cartella in VS Code ed esegui make flash`,
      });
    } catch (err) {
      const fallback = err instanceof Error && err.message ? err.message : 'Errore sconosciuto.';
      setBundleNotice({
        kind: 'error',
        text: `Esporta progetto non riuscito: ${apiErrorMessage(err, fallback)}`,
      });
    } finally {
      setExportBusy(false);
    }
  }

  function openProjectImportPicker() {
    if (sessionActive || bundleBusy) {
      return;
    }
    if (projectImportInputRef.current) {
      projectImportInputRef.current.value = '';
      projectImportInputRef.current.click();
    }
  }

  async function handleProjectImportFile(file: File) {
    if (projectImportInputRef.current) {
      projectImportInputRef.current.value = '';
    }
    setBundleNotice(null);
    if (file.size > MAX_PROJECT_BUNDLE_BYTES) {
      setBundleNotice({
        kind: 'error',
        text: 'Import progetto non riuscito: il file supera il limite di 2 MB.',
      });
      return;
    }
    const lower = file.name.toLowerCase();
    const type = (file.type || '').toLowerCase();
    const accepted =
      lower.endsWith('.zip') ||
      lower.endsWith('.json') ||
      type === 'application/zip' ||
      type === 'application/x-zip-compressed' ||
      type === 'application/json';
    if (!accepted) {
      setBundleNotice({
        kind: 'error',
        text: `Import progetto non riuscito: formato non supportato (${file.name || 'file'}). Usa .zip o .json.`,
      });
      return;
    }
    setBundleBusy(true);
    try {
      const buffer = await file.arrayBuffer();
      const imported = await importProjectBundle(buffer, {
        ...project,
        files: projectFiles,
      });
      const matchingTemplate = templates.find(
        (template) =>
          template.hardware === imported.hardware &&
          template.firmware_version === imported.firmwareVersion,
      );
      if (templates.length > 0 && !matchingTemplate) {
        throw new Error(
          `template firmware non disponibile per ${imported.hardware} ${imported.firmwareVersion}.`,
        );
      }
      const virtualDeviceId =
        imported.virtualDeviceId &&
        simDevices.some((device) => device.id === imported.virtualDeviceId)
          ? imported.virtualDeviceId
          : null;
      const importedYamlState = yamlEditorStateFromFiles(imported.files);
      if (importedYamlState.error) {
        throw new Error(
          `RobotFile non valido a riga ${importedYamlState.error.line}, colonna ${importedYamlState.error.column}: ${importedYamlState.error.message}`,
        );
      }
      setCompileResult(null);
      setCompileError(null);
      setRunAlert(null);
      setSessionNotice(null);
      setStorageNotice(null);
      setActiveFile(DEFAULT_ACTIVE_FILE);
      setYamlText(importedYamlState.yaml);
      setYamlError(null);
      setProject({ ...imported, virtualDeviceId });
      setDeviceErrors({});
      setVirtualError(null);
      setVirtualMessage(null);
      if (virtualDeviceId) {
        setDeviceName('');
        setDeviceCode('');
      } else {
        setDeviceName(imported.name || 'Progetto simulatore');
        setDeviceCode(generateDeviceCodeSuggestion());
      }
      setBundleNotice({
        kind: 'success',
        text: `Progetto importato: ${file.name} · ${PROJECT_FILE_NAMES.length} file firmware aggiornati.`,
      });
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Errore sconosciuto.';
      setBundleNotice({
        kind: 'error',
        text: `Import progetto non riuscito: ${message}`,
      });
    } finally {
      setBundleBusy(false);
    }
  }

  function handleProjectImportChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) {
      return;
    }
    void handleProjectImportFile(file);
  }

  function handleOpenFlash() {
    if (yamlError) {
      setProblemsOpen(true);
      focusYamlError();
      return;
    }
    if (!project.virtualDeviceId) {
      if (!deviceName.trim()) {
        setDeviceName(project.name || 'Progetto simulatore');
      }
      if (!deviceCode.trim()) {
        setDeviceCode(generateDeviceCodeSuggestion());
      }
      setDeviceErrors({});
    }
    setFlashOpen(true);
  }

  const flashProject = useCallback(
    async (simDeviceId: string): Promise<SimulatorFlashResponse> => {
      const result = await flashSimulatorDevice(simDeviceId, {
        language: project.language,
        code: project.code,
        circuit: { components: project.components, wires: project.wires },
      });
      setSimDevices((previous) =>
        previous.map((item) => (item.id === result.device.id ? result.device : item)),
      );
      setCompileResult(result.compile);
      setCompileError(null);
      setProject((previous) => ({ ...previous, virtualDeviceId: result.device.id }));
      return result;
    },
    [project.code, project.components, project.language, project.wires],
  );

  const loadVirtualState = useCallback(async () => {
    if (!activeSim) {
      return;
    }
    try {
      const [device, commandResponse, messageResponse] = await Promise.all([
        getDevice(activeSim.device_id),
        listCommands(activeSim.device_id, { limit: 10 }),
        listMessages(activeSim.device_id, { limit: 6 }),
      ]);
      setDeviceDetail(device);
      setCommands(commandResponse.items);
      setMessages(messageResponse.items);
    } catch (err) {
      setVirtualError(apiErrorMessage(err, 'Impossibile aggiornare lo stato del virtual device.'));
    }
  }, [activeSim]);

  useEffect(() => {
    if (!activeSim) {
      setDeviceDetail(null);
      setCommands([]);
      setMessages([]);
      return;
    }
    void loadVirtualState();
    const timer = window.setInterval(() => {
      if (document.visibilityState !== 'hidden') {
        void loadVirtualState();
      }
    }, 5000);
    const heartbeatTimer = window.setInterval(() => {
      if (document.visibilityState !== 'hidden' && sessionState === 'running') {
        void simulatorIngest(activeSim.id, {
          kind: 'heartbeat',
          payload: { uptime_s: 60 },
        }).catch(() => undefined);
      }
    }, 20000);
    return () => {
      window.clearInterval(timer);
      window.clearInterval(heartbeatTimer);
    };
  }, [activeSim, loadVirtualState, sessionState]);

  async function runIngest(
    payload: Parameters<typeof simulatorIngest>[1],
    successMessage: string,
  ) {
    if (!activeSim || sessionState !== 'running') {
      return;
    }
    setVirtualBusy(true);
    setVirtualError(null);
    setVirtualMessage(null);
    try {
      const response = await simulatorIngest(activeSim.id, payload);
      if (response.outcome === 'ok') {
        setVirtualMessage(successMessage);
      } else {
        const detail =
          response.error && typeof response.error.message === 'string'
            ? response.error.message
            : 'Messaggio rifiutato dal server.';
        setVirtualError(detail);
      }
      await loadVirtualState();
    } catch (err) {
      setVirtualError(apiErrorMessage(err, 'Invio messaggio dal virtual device non riuscito.'));
    } finally {
      setVirtualBusy(false);
    }
  }

  function sendHeartbeat() {
    void runIngest(
      { kind: 'heartbeat', payload: { uptime_s: 120 } },
      'Heartbeat inviato al backend.',
    );
  }

  function sendTelemetry() {
    const value = Number(temperature);
    if (!Number.isFinite(value) || value < -40 || value > 85) {
      setVirtualError('Temperatura non valida: usa un valore tra -40 e 85 °C.');
      return;
    }
    void runIngest(
      {
        kind: 'channel_data',
        channel: 'telemetry',
        payload: { temperature: value, relay_on: relayOn },
      },
      'Telemetria inviata tramite il canale telemetry.',
    );
  }

  function ackCommand(command: CommandDetail, accepted: boolean) {
    void runIngest(
      {
        kind: 'command_ack',
        command_id: command.id,
        status: accepted ? 'accepted' : 'rejected',
        ...(accepted ? {} : { reason: 'Comando rifiutato dal simulatore' }),
      },
      accepted ? `Comando ${command.name} confermato.` : `Comando ${command.name} rifiutato.`,
    );
  }

  function completeCommand(command: CommandDetail, succeeded: boolean) {
    if (succeeded && command.name === 'set_relay' && typeof command.params.on === 'boolean') {
      setRelayOn(command.params.on);
    }
    void runIngest(
      {
        kind: 'command_result',
        command_id: command.id,
        status: succeeded ? 'succeeded' : 'failed',
        ...(succeeded
          ? { result: { ok: true, simulated: true } }
          : { error: 'Esecuzione fallita nel simulatore' }),
      },
      succeeded
        ? `Comando ${command.name} completato con successo.`
        : `Comando ${command.name} segnalato come fallito.`,
    );
  }

  const inboxCommands = commands.filter((command) =>
    ['pending', 'sent', 'acked'].includes(command.status),
  );

  if (loading && templates.length === 0) {
    return (
      <p role="status" className="loading">
        Caricamento simulatore...
      </p>
    );
  }

  return (
    <section aria-labelledby="simulator-heading" className="stack sim-page">
      <div className="page-header">
        <div>
          <p className="eyebrow">RAD / IDE</p>
          <h1 id="simulator-heading">Simulatore di circuiti</h1>
          <p className="muted">
            Progetta il circuito, scrivi e compila il firmware, promuovilo a virtual device e
            interagisci con i suoi messaggi. Ambiente test-lab: il Flash è virtuale, nessun
            hardware fisico viene programmato.
          </p>
        </div>
        <div className="button-row page-actions">
          <button
            type="button"
            className="secondary"
            title="Ripristina il circuito di esempio: board, breadboard, resistenza, pulsante e LED"
            onClick={() => handleCircuitChange(defaultStarterCircuit())}
            disabled={sessionActive}
          >
            Carica esempio
          </button>
          <button
            type="button"
            className="secondary"
            onClick={handleCompileClick}
            disabled={compiling || !project.code.trim() || sessionActive}
          >
            {compiling ? 'Compilazione...' : 'Compila'}
          </button>
          <button
            type="button"
            className="secondary"
            onClick={() => setPlaybookOpen(true)}
          >
            Playbook
          </button>
          <button
            type="button"
            className="secondary"
            onClick={() => void handleExportProject()}
            disabled={bundleBusy || exportBusy || sessionActive}
            title="Esporta il progetto firmware per VS Code: stesso pacchetto del Boilerplate firmware (Makefile, AGENTS.md, .docs, src/, include/, robotfile.yaml, project.json). Apri la cartella ed esegui make flash."
          >
            {exportBusy ? 'Esportazione...' : 'Esporta progetto'}
          </button>
          <button
            type="button"
            className="secondary"
            onClick={openProjectImportPicker}
            disabled={bundleBusy || sessionActive}
            title="Importa un progetto .zip o .json esportato dal simulatore e modificato in VS Code"
          >
            {bundleBusy ? 'Importazione...' : 'Importa progetto'}
          </button>
          <button
            type="button"
            className="secondary"
            onClick={handleOpenFlash}
            disabled={!project.code.trim() || templates.length === 0}
            title="Flash virtuale: installa il firmware sul dispositivo virtuale"
          >
            Flash
          </button>
          <input
            ref={projectImportInputRef}
            type="file"
            className="sr-only"
            accept=".zip,.json,application/zip,application/json"
            aria-label="Scegli file progetto da importare"
            onChange={handleProjectImportChange}
          />
        </div>
      </div>

      {error && (
        <div className="error-banner" role="alert">
          <p>{error}</p>
          <button type="button" className="secondary" onClick={() => void loadData()}>
            Riprova
          </button>
        </div>
      )}

      {storageNotice && (
        <div className="warning-banner sim-storage-notice" role="status">
          <p>{storageNotice}</p>
          <button
            type="button"
            className="secondary"
            onClick={() => setStorageNotice(null)}
          >
            Chiudi avviso
          </button>
        </div>
      )}

      {bundleNotice && (
        <div
          className={
            bundleNotice.kind === 'success' ? 'success-banner' : 'error-banner'
          }
          role={bundleNotice.kind === 'success' ? 'status' : 'alert'}
        >
          <p>{bundleNotice.text}</p>
          <button
            type="button"
            className="secondary"
            onClick={() => setBundleNotice(null)}
          >
            Chiudi
          </button>
        </div>
      )}

      {!loaded && !error ? (
        <p role="status" className="loading">
          Caricamento simulatore...
        </p>
      ) : loaded ? (
        <>
          <div className="panel sim-project-bar">
            <div className="field">
              <label htmlFor="sim-project-name">Nome progetto</label>
              <input
                id="sim-project-name"
                value={project.name}
                onChange={(event) => updateProject({ name: event.target.value })}
                autoComplete="off"
                disabled={sessionActive}
              />
            </div>
            <div className="field">
              <label htmlFor="sim-template-select">Template firmware</label>
              <select
                id="sim-template-select"
                value={selectedTemplate?.id || ''}
                onChange={(event) => handleTemplateChange(event.target.value)}
                disabled={sessionActive}
              >
                {!selectedTemplate && <option value="">Seleziona template...</option>}
                {templates.map((template) => (
                  <option key={template.id} value={template.id}>
                    {template.hardware} · {template.firmware_version} · C bare-metal
                  </option>
                ))}
              </select>
            </div>
            <div className="sim-template-summary">
              {selectedTemplate ? (
                <>
                  <strong>{selectedTemplate.hardware}</strong> · firmware{' '}
                  {selectedTemplate.firmware_version}
                  <div className="muted">
                    {selectedTemplate.hardware_description || selectedTemplate.description}
                  </div>
                </>
              ) : (
                <span className="muted">
                  Nessun template selezionato: scegli una versione dal catalogo per precaricare
                  il codice.
                </span>
              )}
            </div>
          </div>

          <section
            className="panel sim-assistant-panel"
            aria-labelledby="sim-assistant-heading"
          >
            <div className="section-header sim-panel-header">
              <div>
                <h2 id="sim-assistant-heading">Assistente AI</h2>
                <p className="muted">
                  Descrivi il circuito che vuoi o le modifiche da fare: l’assistente propone
                  circuito e firmware aggiornati, che potrai rivedere e applicare.
                </p>
              </div>
              <span className="badge badge-neutral">
                {assistantStatus?.model
                  ? `DeepSeek · ${assistantStatus.model}`
                  : 'Assistente non disponibile'}
              </span>
            </div>

            {assistantStatus && !assistantStatus.ready && (
              <p className="warning-banner" role="status">
                {assistantStatus.error ||
                  'Assistente AI non configurato: imposta DEEPSEEK_API_KEY nel file .env del servizio.'}
              </p>
            )}
            {assistantStatus?.ready && (
              <p className="muted sim-assistant-config-note">
                Modello configurato in <code>config/assistant.yaml</code>. La proposta viene
                validata dal server e applicata solo quando premi <strong>Applica proposta</strong>.
              </p>
            )}

            <div className="field">
              <label htmlFor="sim-assistant-prompt">Richiesta all’assistente</label>
              <textarea
                id="sim-assistant-prompt"
                className="sim-assistant-textarea"
                rows={3}
                value={assistantPrompt}
                onChange={(event) => setAssistantPrompt(event.target.value)}
                placeholder="Es. Accendi il LED rosso quando premi il pulsante e aggiungi una resistenza da 330 Ω..."
                disabled={assistantBusy || !assistantStatus?.ready}
                maxLength={4000}
              />
            </div>

            <div className="sim-assistant-tools">
              <div className="field">
                <label htmlFor="sim-assistant-file">Allega file o foto (opzionale)</label>
                <input
                  ref={assistantFileRef}
                  id="sim-assistant-file"
                  type="file"
                  multiple
                  accept=".txt,.md,.pdf,.png,.jpg,.jpeg,.webp"
                  onChange={(event) =>
                    handleAssistantFilesSelected(Array.from(event.target.files || []))
                  }
                  disabled={assistantBusy || !assistantStatus?.ready}
                />
                <p className="sim-property-help">
                  Fino a 3 file: testo, Markdown, PDF o foto PNG/JPG/WebP (analizzate
                  direttamente dal modello visivo). Massimo 5 MB in totale; i file non vengono
                  salvati.
                </p>
              </div>
              <div className="sim-assistant-file-info">
                {assistantFiles.length > 0 ? (
                  <>
                    <span>
                      Allegati selezionati: <strong>{assistantFiles.length}</strong>
                    </span>
                    <ul className="sim-assistant-file-list">
                      {assistantFiles.map((file, index) => (
                        <li key={`${file.name}-${index}`}>
                          <span>
                            Allegato: <strong>{file.name}</strong>
                          </span>
                          <button
                            type="button"
                            className="link-button"
                            onClick={() => removeAssistantFile(index)}
                            disabled={assistantBusy}
                            aria-label={`Rimuovi ${file.name}`}
                          >
                            Rimuovi
                          </button>
                        </li>
                      ))}
                    </ul>
                    <button
                      type="button"
                      className="link-button"
                      onClick={clearAssistantFiles}
                      disabled={assistantBusy}
                    >
                      Rimuovi tutti gli allegati
                    </button>
                  </>
                ) : (
                  <span className="muted">Nessun allegato selezionato.</span>
                )}
              </div>
            </div>

            <div className="button-row sim-assistant-actions">
              <button
                type="button"
                className="primary"
                onClick={() => void handleAssistantSubmit()}
                disabled={
                  assistantBusy || !assistantStatus?.ready || !assistantPrompt.trim()
                }
              >
                {assistantBusy ? 'Elaborazione proposta...' : 'Chiedi proposta'}
              </button>
              {assistantResult && (
                <button
                  type="button"
                  className="secondary"
                  onClick={() => setAssistantResult(null)}
                  disabled={assistantBusy}
                >
                  Scarta proposta
                </button>
              )}
            </div>

            {assistantError && (
              <p className="error-banner" role="alert">
                {assistantError}
              </p>
            )}
            {assistantApplied && (
              <p className="success-banner" role="status">
                {assistantApplied}
              </p>
            )}

            {assistantResult && (
              <div
                className="sim-assistant-result"
                role="region"
                aria-label="Proposta dell’assistente"
              >
                <div className="sim-assistant-result-head">
                  <div>
                    <h3>Proposta pronta</h3>
                    <p className="muted">
                      <strong>{assistantResult.proposal.name}</strong> ·{' '}
                      {assistantResult.proposal.hardware}{' '}
                      {assistantResult.proposal.firmware_version} · C bare-metal
                    </p>
                  </div>
                  <span
                    className={`badge ${assistantResult.compile.success ? 'badge-online' : 'badge-error'}`}
                  >
                    {assistantResult.compile.success
                      ? 'Compilazione verificata'
                      : 'Compilazione non valida'}
                  </span>
                </div>
                <p>{assistantResult.summary}</p>
                {assistantResult.notes.length > 0 && (
                  <ul className="sim-assistant-notes">
                    {assistantResult.notes.map((note) => (
                      <li key={note}>{note}</li>
                    ))}
                  </ul>
                )}
                <p className="muted sim-assistant-stats">
                  {assistantResult.proposal.circuit.components.length} widget ·{' '}
                  {assistantResult.proposal.circuit.wires.length} fili ·{' '}
                  {assistantResult.proposal.code.length} caratteri di firmware ·{' '}
                  {assistantResult.compile.size_bytes} byte compilati
                </p>
                <div className="button-row">
                  <button type="button" className="primary" onClick={applyAssistantProposal}>
                    Applica proposta
                  </button>
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => setAssistantResult(null)}
                  >
                    Scarta proposta
                  </button>
                </div>
              </div>
            )}
          </section>

          <CircuitCanvas
            circuit={{ components: project.components, wires: project.wires }}
            hardwareCodes={hardwareCodes}
            onChange={handleCircuitChange}
            sessionState={sessionState}
            canInteract={sessionState === 'running'}
            onPauseToggle={handlePauseToggle}
            onSessionReset={handleSessionReset}
            belowCanvas={
              <div className="sim-run-dock">
                <SimRunPanel
                  state={sessionState}
                  elapsedMs={elapsedMs}
                  blockedReason={blockedReason}
                  busy={runBusy}
                  notice={sessionNotice}
                  onRun={() => void handleRun()}
                  onStop={handleStop}
                />
                {blockedReason && sessionState === 'idle' && (
                  <p className="sim-run-block-note warning-banner" role="status">
                    <strong>RUN non disponibile:</strong> {blockedReason}.{' '}
                    <button
                      type="button"
                      className="link-button"
                      onClick={() => {
                        if (yamlError) {
                          focusYamlError();
                        } else {
                          setProblemsOpen(true);
                          focusFirstProblem();
                        }
                      }}
                    >
                      Apri Problemi
                    </button>
                  </p>
                )}
              </div>
            }
          />
          <div className="sim-session-panels">
            <div className="sim-session-tools" role="toolbar" aria-label="Strumenti sessione">
              <button
                type="button"
                className={`secondary${problemsOpen ? ' is-active' : ''}`}
                aria-expanded={problemsOpen}
                aria-controls="sim-problems-panel"
                onClick={() => setProblemsOpen((open) => !open)}
              >
                Problemi
                {compileResult && compileResult.diagnostics.length > 0
                  ? ` (${compileResult.diagnostics.length})`
                  : ''}
              </button>
              <button
                type="button"
                className={`secondary${consoleOpen ? ' is-active' : ''}`}
                aria-expanded={consoleOpen}
                aria-controls="sim-console-panel"
                onClick={() => setConsoleOpen((open) => !open)}
              >
                Console seriale
              </button>
              <label className="sim-console-auto">
                <input
                  type="checkbox"
                  checked={consoleAutoOpen}
                  onChange={(event) => setConsoleAutoOpen(event.target.checked)}
                />
                Apri console all’avvio
              </label>
            </div>
            {(problemsOpen || runAlert || compileError) && (
              <section
                id="sim-problems-panel"
                ref={problemsRef}
                tabIndex={-1}
                className="panel sim-problems-panel"
                aria-labelledby="sim-problems-heading"
              >
                <div className="section-header sim-panel-header">
                  <div>
                    <h2 id="sim-problems-heading">Problemi</h2>
                    <p className="muted">
                      Errori bloccanti di compilazione o avvio della simulazione.
                    </p>
                  </div>
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => setProblemsOpen(false)}
                  >
                    Chiudi
                  </button>
                </div>
                {runAlert && (
                  <p className="error-banner" role="alert">
                    {runAlert}
                  </p>
                )}
                {compileError && (
                  <p className="error-banner" role="alert">
                    {compileError}
                  </p>
                )}
                {compileResult && compileResult.diagnostics.length > 0 ? (
                  <ol className="sim-problems-list">
                    {compileResult.diagnostics.map((item, index) => (
                      <li
                        key={`${item.line}-${item.column}-${index}`}
                        ref={index === 0 ? firstProblemRef : undefined}
                        tabIndex={index === 0 ? -1 : undefined}
                        className={item.severity === 'error' ? 'is-error' : ''}
                      >
                        <strong>
                          {item.severity === 'error' ? 'Errore' : 'Avviso'} · riga {item.line},
                          colonna {item.column}
                        </strong>
                        <span>{item.message}</span>
                      </li>
                    ))}
                  </ol>
                ) : (
                  !runAlert &&
                  !compileError && (
                    <p className="muted">Nessun problema bloccante rilevato.</p>
                  )
                )}
              </section>
            )}
            {consoleOpen && (
              <section
                id="sim-console-panel"
                className="panel sim-console-panel"
                aria-labelledby="sim-console-heading"
              >
                <div className="section-header sim-panel-header">
                  <div>
                    <h2 id="sim-console-heading">Console seriale</h2>
                    <p className="muted">Output del firmware e del dispositivo virtuale.</p>
                  </div>
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => setConsoleOpen(false)}
                  >
                    Nascondi
                  </button>
                </div>
                {consoleLines.length === 0 ? (
                  <p className="muted sim-console-empty">
                    Premi RUN nella pulsantiera per vedere l’output seriale del firmware e i
                    messaggi del dispositivo virtuale.
                  </p>
                ) : (
                  <pre className="sim-console-output" aria-label="Output console seriale">
                    {consoleLines.join('\n')}
                  </pre>
                )}
              </section>
            )}
          </div>

          <div className="sim-lower-grid">
            <div className="sim-editor-column">
            <section className="panel sim-code-panel" aria-labelledby="sim-code-heading">
              <div className="section-header sim-panel-header">
                <div>
                  <h2 id="sim-code-heading">Editor firmware</h2>
                  <p className="muted">
                    C bare-metal · {project.hardware} {project.firmwareVersion} · Ctrl+Invio
                    per RUN, Ctrl+Shift+Invio per STOP
                  </p>
                </div>
                <button
                  type="button"
                  className="secondary"
                  onClick={handleCompileClick}
                  disabled={compiling || !project.code.trim() || sessionActive}
                >
                  {compiling ? 'Compilazione...' : 'Compila'}
                </button>
              </div>
              <p className="muted sim-robotfile-note" role="note">
                <strong>RobotFile statico.</strong> Il file <code>robotfile.h</code> contiene la
                costante <code>static const char ROBOTFILE_YAML[]</code> (YAML v1); il tab{' '}
                <code>robotfile.h</code> apre l’editor YAML e rigenera il letterale solo quando il
                YAML è valido. Il server lo estrae dal sorgente e verifica hardware, firmware,
                board, pin e coerenza con il firmware. Il broker simulato è configurato in{' '}
                <code>broker_config.h</code>.
              </p>
              <div className="sim-file-tabs" role="tablist" aria-label="File del progetto firmware">
                {PROJECT_FILE_NAMES.map((name) => (
                  <button
                    key={name}
                    type="button"
                    role="tab"
                    id={`sim-file-tab-${name.replace('.', '-')}`}
                    aria-selected={activeFile === name}
                    aria-controls="sim-file-editor-panel"
                    className={`sim-file-tab${activeFile === name ? ' is-active' : ''}`}
                    onClick={() => setActiveFile(name)}
                  >
                    {name === 'robotfile.h' && (
                      <span className="sim-file-badge yaml" aria-hidden="true">
                        YML
                      </span>
                    )}
                    {name}
                  </button>
                ))}
              </div>
              <div className="sim-file-meta">
                <span>
                  <strong>{activeFile}</strong>{' '}
                  <span className="muted">
                    ·{' '}
                    {activeFile === 'robotfile.h'
                      ? 'Modificabile · RobotFile YAML (vista strutturata)'
                      : READ_ONLY_FILES.has(activeFile)
                        ? 'Sola lettura'
                        : 'Modificabile'}
                  </span>
                </span>
                <span className="muted">{FILE_DESCRIPTIONS[activeFile]}</span>
              </div>
              <div
                id="sim-file-editor-panel"
                role="tabpanel"
                aria-labelledby={`sim-file-tab-${activeFile.replace('.', '-')}`}
              >
                {activeFile === 'robotfile.h' ? (
                  <RobotFileYamlEditor
                    value={yamlText}
                    error={yamlError}
                    generatedC={projectFiles['robotfile.h'] ?? ''}
                    readOnly={sessionActive}
                    onChange={handleYamlChange}
                  />
                ) : (
                  <SimulatorCodeEditor
                    code={projectFiles[activeFile] ?? ''}
                    language={activeFile === 'README.md' ? 'markdown' : 'c'}
                    onChange={(content) => handleFileChange(activeFile, content)}
                    diagnostics={compileResult?.diagnostics || []}
                    readOnly={sessionActive || READ_ONLY_FILES.has(activeFile)}
                  />
                )}
              </div>
              {compileError && (
                <p className="error-banner" role="alert">
                  {compileError}
                </p>
              )}
              {compileResult && (
                <div
                  className={`sim-compile-result ${compileResult.success ? 'is-success' : 'is-error'}`}
                  role="status"
                >
                  {compileResult.success ? (
                    <>
                      <strong>Compilazione riuscita.</strong> {compileResult.artifact_id} ·{' '}
                      {compileResult.size_bytes} byte · checksum{' '}
                      <code title={compileResult.checksum || undefined}>
                        {compileResult.checksum?.slice(0, 16)}…
                      </code>
                    </>
                  ) : (
                    <>
                      <strong>Compilazione non riuscita.</strong> Correggi gli errori e riprova.
                    </>
                  )}
                  {compileResult.diagnostics.length > 0 && (
                    <ul className="sim-diagnostics">
                      {compileResult.diagnostics.map((item, index) => (
                        <li
                          key={`${item.line}-${item.column}-${index}`}
                          className={item.severity === 'error' ? 'is-error' : ''}
                        >
                          riga {item.line}, colonna {item.column}: {item.message}
                        </li>
                      ))}
                    </ul>
                  )}
                  <span className="muted">
                    Compilatore virtuale {compileResult.compiler} (test-lab): genera un
                    artefatto simulato per il Flash virtuale.
                  </span>
                </div>
              )}
            </section>
            </div>

            <section className="panel sim-device-panel" aria-labelledby="sim-device-heading">
              <div className="section-header sim-panel-header">
                <div>
                  <h2 id="sim-device-heading">Virtual device</h2>
                  <p className="muted">
                    {activeSim
                      ? 'Dispositivo virtuale collegato al progetto: scambia messaggi con il backend.'
                      : 'Crea il dispositivo virtuale del progetto con le proprietà visibili in Dispositivi.'}
                  </p>
                </div>
              </div>

              {virtualError && (
                <p className="error-banner" role="alert">
                  {virtualError}
                </p>
              )}
              {virtualMessage && (
                <p className="success-banner" role="status">
                  {virtualMessage}
                </p>
              )}

              {!activeSim ? (
                <>
                  <p className="muted">
                    Compila nome, codice, hardware e firmware: il dispositivo virtuale viene
                    registrato con queste proprietà ed è visibile anche in Dispositivi.
                  </p>
                  <VirtualDeviceCreateForm
                    idPrefix="sim-create"
                    templates={templates}
                    name={deviceName}
                    code={deviceCode}
                    hardware={project.hardware}
                    firmwareVersion={project.firmwareVersion}
                    fieldErrors={deviceErrors}
                    disabled={virtualBusy}
                    onNameChange={(value) => {
                      setDeviceName(value);
                      setDeviceErrors((previous) => ({ ...previous, name: undefined }));
                    }}
                    onCodeChange={(value) => {
                      setDeviceCode(value);
                      setDeviceErrors((previous) => ({ ...previous, code: undefined }));
                    }}
                    onTemplateChange={handleTemplateChange}
                  />
                  <div className="button-row sim-device-actions">
                    <button
                      type="button"
                      className="primary"
                      onClick={() => void handleCreateVirtualDevice()}
                      disabled={virtualBusy || !project.code.trim()}
                    >
                      {virtualBusy ? 'Creazione...' : 'Crea dispositivo virtuale'}
                    </button>
                  </div>
                </>
              ) : (
                <>
                  <p
                    className={`sim-virtual-state sim-virtual-state-${sessionState}`}
                    role="status"
                  >
                    {deviceDetail?.status === 'disabled'
                      ? 'Disabilitato · il dispositivo non è attivo'
                      : sessionState === 'running'
                        ? 'Online · simulazione in esecuzione'
                        : sessionState === 'paused'
                          ? 'In pausa · simulazione sospesa'
                          : 'Offline · premi RUN per interagire'}
                  </p>
                  {sessionState === 'paused' && (
                    <p className="warning-banner">
                      La simulazione è in pausa: premi RUN per riprendere e inviare comandi.
                    </p>
                  )}
                  <dl className="summary-grid sim-device-summary">
                    <div>
                      <dt>Nome dispositivo</dt>
                      <dd>{activeSim.name}</dd>
                    </div>
                    <div>
                      <dt>Codice dispositivo</dt>
                      <dd>
                        <code>{activeSim.hardware_uid}</code>
                      </dd>
                    </div>
                    <div>
                      <dt>Tipo</dt>
                      <dd>
                        <span className="badge badge-virtual">Virtuale</span>
                      </dd>
                    </div>
                    <div>
                      <dt>Hardware</dt>
                      <dd>{hardwareLabel(activeSim.hardware)}</dd>
                    </div>
                    <div>
                      <dt>Firmware</dt>
                      <dd>{activeSim.firmware_version}</dd>
                    </div>
                    <div>
                      <dt>Codice firmware</dt>
                      <dd>
                        {activeSim.firmware_code || selectedTemplate?.firmware_code || '—'}
                      </dd>
                    </div>
                    <div>
                      <dt>Stato</dt>
                      <dd>
                        <span
                          className={`badge ${sessionState === 'running' ? 'badge-online' : 'badge-offline'}`}
                        >
                          {deviceDetail?.status === 'disabled'
                            ? 'Disabilitato'
                            : sessionState === 'running'
                              ? 'Online'
                              : sessionState === 'paused'
                                ? 'In pausa'
                                : 'Offline'}
                        </span>
                      </dd>
                    </div>
                    <div>
                      <dt>Firmware flash</dt>
                      <dd>
                        {activeSim.flashed_at
                          ? `${formatDate(activeSim.flashed_at)} · ${activeSim.flashed_checksum?.slice(0, 8)}…`
                          : 'Mai flashato'}
                      </dd>
                    </div>
                  </dl>
                  <div className="button-row sim-device-actions">
                    <ActionMenu
                      ariaLabel="Azioni dispositivo virtuale"
                      menuAriaLabel={`Azioni per ${activeSim.name}`}
                      items={[
                        {
                          id: 'open-devices',
                          label: 'Apri in Dispositivi',
                          icon: <DevicesIcon />,
                          to: `/devices/${activeSim.device_id}`,
                        },
                        {
                          id: 'unbind',
                          label: 'Sgancia dal progetto',
                          icon: <CloseIcon />,
                          onSelect: handleUnbindVirtualDevice,
                          disabled: virtualBusy || sessionActive,
                        },
                        {
                          id: 'heartbeat',
                          label: 'Invia heartbeat',
                          icon: <RefreshIcon />,
                          dividerBefore: true,
                          onSelect: sendHeartbeat,
                          disabled: virtualBusy || sessionState !== 'running',
                          title:
                            sessionState === 'running'
                              ? 'Invia heartbeat del virtual device'
                              : 'La simulazione è in pausa: premi RUN per riprendere e inviare comandi.',
                        },
                      ]}
                    />
                  </div>
                  <div className="sim-telemetry-box">
                    <h3>Dati in uscita</h3>
                    <div className="sim-telemetry-grid">
                      <div className="field">
                        <label htmlFor="sim-temperature">Temperatura (°C)</label>
                        <input
                          id="sim-temperature"
                          type="number"
                          min={-40}
                          max={85}
                          step="0.1"
                          value={temperature}
                          onChange={(event) => setTemperature(event.target.value)}
                          disabled={sessionState !== 'running'}
                        />
                      </div>
                      <div className="field field-switch">
                        <span className="field-label" id="sim-relay-label">
                          Relè virtuale
                        </span>
                        <ToggleSwitch
                          id="sim-relay"
                          checked={relayOn}
                          onChange={(value) => {
                            if (sessionState === 'running') {
                              setRelayOn(value);
                            }
                          }}
                          activeLabel="ON"
                          inactiveLabel="OFF"
                          ariaLabel="Relè virtuale"
                          disabled={sessionState !== 'running'}
                        />
                      </div>
                      <div className="field sim-telemetry-action">
                        <button
                          type="button"
                          className="primary"
                          onClick={sendTelemetry}
                          disabled={virtualBusy || sessionState !== 'running'}
                          title={
                            sessionState === 'running'
                              ? 'Invia telemetria del virtual device'
                              : 'La simulazione è in pausa: premi RUN per riprendere e inviare comandi.'
                          }
                        >
                          Invia telemetria
                        </button>
                      </div>
                    </div>
                  </div>

                  <div className="sim-inbox">
                    <h3>Comandi in arrivo</h3>
                    {inboxCommands.length === 0 ? (
                      <p className="muted">
                        Nessun comando in attesa. Invia un comando dalla pagina Dispositivo e
                        comparirà qui.
                      </p>
                    ) : (
                      <ul className="sim-command-list">
                        {inboxCommands.map((command) => (
                          <li key={command.id} className="sim-command-item">
                            <div className="sim-command-head">
                              <strong>{command.name}</strong>
                              <CommandStatusBadge status={command.status} />
                            </div>
                            <span className="muted">
                              {formatDate(command.issued_at)}
                              {Object.keys(command.params).length > 0
                                ? ` · ${payloadPreview(command.params)}`
                                : ''}
                            </span>
                            <div className="button-row">
                              {(command.status === 'pending' || command.status === 'sent') && (
                                <>
                                  <button
                                    type="button"
                                    className="primary"
                                    onClick={() => ackCommand(command, true)}
                                    disabled={virtualBusy || sessionState !== 'running'}
                                  >
                                    Conferma ricezione
                                  </button>
                                  <button
                                    type="button"
                                    className="secondary"
                                    onClick={() => ackCommand(command, false)}
                                    disabled={virtualBusy || sessionState !== 'running'}
                                  >
                                    Rifiuta
                                  </button>
                                </>
                              )}
                              {command.status === 'acked' && (
                                <>
                                  <button
                                    type="button"
                                    className="primary"
                                    onClick={() => completeCommand(command, true)}
                                    disabled={virtualBusy || sessionState !== 'running'}
                                  >
                                    Invia esito positivo
                                  </button>
                                  <button
                                    type="button"
                                    className="secondary"
                                    onClick={() => completeCommand(command, false)}
                                    disabled={virtualBusy || sessionState !== 'running'}
                                  >
                                    Invia esito negativo
                                  </button>
                                </>
                              )}
                            </div>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>

                  <div className="sim-message-log">
                    <h3>Messaggi recenti del virtual device</h3>
                    {messages.length === 0 ? (
                      <p className="muted">Nessun messaggio scambiato con il backend.</p>
                    ) : (
                      <ul className="sim-message-list">
                        {messages.map((message) => (
                          <li key={message.id}>
                            <span className="muted">{formatDate(message.received_at)}</span>{' '}
                            <strong>{messageKindLabel(message.kind)}</strong>{' '}
                            <span
                              className={`badge ${message.outcome === 'ok' ? 'badge-online' : 'badge-error'}`}
                            >
                              {messageOutcomeLabel(message.outcome)}
                            </span>
                            <div className="sim-message-payload mono">
                              {message.channel ? `${message.channel} · ` : ''}
                              {payloadPreview(message.payload)}
                            </div>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </>
              )}
            </section>
          </div>

          <FlashWizard
            open={flashOpen}
            project={project}
            templates={templates}
            boundDevice={activeSim}
            createName={deviceName}
            createCode={deviceCode}
            createFieldErrors={deviceErrors}
            onClose={() => setFlashOpen(false)}
            onCompile={compileProject}
            onPromote={promoteProject}
            onFlash={flashProject}
            onTemplateChange={handleTemplateChange}
            onCreateNameChange={(value) => {
              setDeviceName(value);
              setDeviceErrors((previous) => ({ ...previous, name: undefined }));
            }}
            onCreateCodeChange={(value) => {
              setDeviceCode(value);
              setDeviceErrors((previous) => ({ ...previous, code: undefined }));
            }}
          />
          <PlaybookPanel
            open={playbookOpen}
            project={project}
            onClose={() => setPlaybookOpen(false)}
          />
        </>
      ) : null}
    </section>
  );
}
