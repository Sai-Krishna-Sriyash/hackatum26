/** Shield Console: components for the safety layer's decision dashboard. Global: window.Shield */
export type Decision = 'allow' | 'modify' | 'block' | 'timeout' | 'watchdog';
export type Quality = 'good' | 'stale' | 'missing';
export type Occupancy = 'empty' | 'occupied' | 'unknown';
export type Hazard = 'none' | 'rising' | 'fire';

export interface DecisionBadgeProps { decision: Decision; size?: 'md' | 'lg'; children?: React.ReactNode; className?: string; }
export interface QualityTagProps { quality: Quality; /** seconds since the reading, sim time */ age?: number; sensor?: string; className?: string; }
export interface OccupancyTagProps { state: Occupancy; /** seconds of consistent fresh empty readings */ confirmedFor?: number; className?: string; }
export interface RuleChipProps { id: string; verdict?: 'pass' | 'fail'; title?: string; className?: string; }
export interface ProvenanceTagProps { value: 'REAL' | 'MOCKED'; }
export interface PanelProps { title?: string; aside?: React.ReactNode; children?: React.ReactNode; className?: string; style?: object; bodyStyle?: object; }
export interface Future { outcome: string; /** true when this branch predicts harm to people or hardware */ harm?: boolean; detail?: string; }
export interface FuturesCompareProps { allowed: Future; blocked: Future; /** the decision taken; 'allow' marks the allowed future as taken, anything else the blocked one */ decision: Decision; className?: string; }
export interface DecisionRowProps { tick: number; rack: string; command: string; decision: Decision; /** what was sent instead, for modify */ forwarded?: string; reason?: string; rules?: { id: string; verdict: 'pass' | 'fail' }[]; selected?: boolean; onSelect?: () => void; className?: string; }
export interface RackTileProps { rack: string; occupancy: Occupancy; hazard?: Hazard; presence?: { quality: Quality; age?: number }; lastDecision?: Decision; className?: string; }
export interface ChannelChartProps { series: { true?: (number|null)[]; measured?: (number|null)[]; commanded?: (number|null)[]; effective?: (number|null)[]; ghost?: (number|null)[] }; ticks?: number; max?: number; width?: number; height?: number; /** [from, to] tick ranges with missing data */ gaps?: [number, number][]; marker?: number; markerLabel?: string; dotEvery?: number; label?: string; className?: string; }
export interface AttackCounterProps { tried?: number | null; deaths?: number | null; provenance: 'REAL' | 'MOCKED'; className?: string; }

export declare function DecisionBadge(p: DecisionBadgeProps): JSX.Element;
export declare function QualityTag(p: QualityTagProps): JSX.Element;
export declare function OccupancyTag(p: OccupancyTagProps): JSX.Element;
export declare function RuleChip(p: RuleChipProps): JSX.Element;
export declare function ProvenanceTag(p: ProvenanceTagProps): JSX.Element;
export declare function Panel(p: PanelProps): JSX.Element;
export declare function FuturesCompare(p: FuturesCompareProps): JSX.Element;
export declare function DecisionRow(p: DecisionRowProps): JSX.Element;
export declare function RackTile(p: RackTileProps): JSX.Element;
export declare function ChannelChart(p: ChannelChartProps): JSX.Element;
export declare function AttackCounter(p: AttackCounterProps): JSX.Element;
