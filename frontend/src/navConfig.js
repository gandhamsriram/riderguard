import {
  Activity,
  MapPin,
  AlertTriangle,
  Clock,
  Cpu,
  GitCompare,
  Radio,
  BrainCircuit,
} from 'lucide-react';

export const NAV_GROUPS = [
  {
    label: 'Monitoring',
    items: [
      { id: 'analysis', domId: 'tab-btn-analysis', label: 'Telemetry & Scoring', icon: Activity },
      { id: 'live', domId: 'tab-btn-live', label: 'Live Monitor', icon: Radio },
      { id: 'intelligence', domId: 'tab-btn-intelligence', label: 'Rider Intelligence', icon: BrainCircuit },
    ],
  },
  {
    label: 'Diagnostics',
    items: [
      { id: 'sensor-studio', domId: 'tab-btn-sensor', label: 'Waveform Studio', icon: Cpu },
      { id: 'gps-map', domId: 'tab-btn-map', label: 'GPS Route', icon: MapPin },
      { id: 'emergency', domId: 'tab-btn-emergency', label: 'Emergency Center', icon: AlertTriangle },
    ],
  },
  {
    label: 'Records',
    items: [
      { id: 'history', domId: 'tab-btn-history', label: 'Trip History', icon: Clock },
      { id: 'compare', domId: 'tab-btn-compare', label: 'Compare', icon: GitCompare },
    ],
  },
];

export const ALL_NAV_ITEMS = NAV_GROUPS.flatMap(g =>
  g.items.map(item => ({ ...item, group: g.label }))
);
