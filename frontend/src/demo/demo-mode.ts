/** 演示模式开关（/demo 路由 layout 挂载时启用） */

let demoMode = false;

export function isDemoMode(): boolean {
  return demoMode;
}

export function setDemoMode(enabled: boolean): void {
  demoMode = enabled;
}
