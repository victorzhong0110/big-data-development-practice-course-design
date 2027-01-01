export const WINDOWS = Object.freeze([70, 80]);
export const WORKSPACES = Object.freeze([
  { id: 'overview', label: '系统总览' },
  { id: 'features', label: '数据与特征' },
  { id: 'profile', label: '用户画像' },
  { id: 'rankings', label: '推荐链路' },
  { id: 'lab', label: '实验室' },
  { id: 'versions', label: '模型版本' },
  { id: 'monitoring', label: '运行监控' },
]);
export const WORKSPACE_IDS = Object.freeze(WORKSPACES.map((w) => w.id));
export const POLICY_BANDS = Object.freeze({ smallMax: 20, midMax: 50 });
export const DEFAULT_EDITION = 'ml32-display-1';
export const SOURCE_LABEL = Object.freeze({ live: '本机实时计算', rebuild: '本机重建版', archive: '显式存档', synthetic: '合成示例' });
