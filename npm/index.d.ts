/** vRSI log format version read by this package. */
export const FORMAT: "vrsi/0.1";
export const GENESIS: string;
export const version: string;

export interface VrsiRecord {
  v: "vrsi/0.1";
  t: string;
  id?: string;
  run?: string;
  seq: number;
  ts?: string;
  tns?: string;
  prev: string;
  pd?: "none" | "pseudo" | "ref";
  src?: "obs" | "inf" | "imp";
  x?: Record<string, unknown>;
  [field: string]: unknown;
}

export interface VerifyReport {
  ok: boolean;
  records: number;
  segments: number;
  encryptedLines: number;
  head: string;
  errors: string[];
  warnings: string[];
}

export interface RecordFilter {
  since?: number;
  until?: number;
  types?: string[] | null;
  run?: string | null;
}

export class Store {
  constructor(root: string);
  readonly root: string;
  readonly storeId: string;
  readonly encrypted: boolean;
  readonly manifest: Record<string, unknown>;
  segments(): number[];
  segmentPath(seg: number): string;
  records(filter?: RecordFilter): Generator<VrsiRecord>;
  verify(): VerifyReport;
}

export function verify(store: Store): VerifyReport;
export function canonicalize(value: unknown): string;
export class CanonicalizationError extends Error {}
export function sha256hex(data: Uint8Array | string): string;

export const bitset: {
  decode(b64: string, n: number): boolean[];
  encode(bools: boolean[]): string;
  indices(bools: boolean[]): number[];
};

export interface PythonInfo { cmd: string; pre: string[]; major: number; minor: number; vrsi: string | null }
export function findPython(): PythonInfo | null;
export function runPython(args: string[], opts?: { stdio?: "inherit" | "pipe" }): { status: number; error?: string };
