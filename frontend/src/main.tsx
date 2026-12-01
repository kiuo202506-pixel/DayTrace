import React from 'react';
import ReactDOM from 'react-dom/client';
import { App } from './App';
import './index.css';

interface ErrorBoundaryState {
  hasError: boolean;
  message: string;
}

class AppErrorBoundary extends React.Component<{ children: React.ReactNode }, ErrorBoundaryState> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false, message: '' };
  }

  static getDerivedStateFromError(err: Error): ErrorBoundaryState {
    return { hasError: true, message: err?.message || '页面渲染遇到未预期异常' };
  }

  override render() {
    if (this.state.hasError) {
      return (
        <div className="min-h-dvh w-full flex items-center justify-center bg-[var(--bg-stage)] text-[var(--ink-primary)] p-6">
          <div className="max-w-md w-full rounded-3xl apple-glass p-7 space-y-4 text-center">
            <h1 className="text-[18px] font-bold">界面渲染遇到临时异常</h1>
            <p className="text-[13px] leading-relaxed text-[var(--ink-secondary)]">
              本地录音与 SQLite 数据库完好无损。你可以直接刷新恢复当前视图，或切入沙箱演示模式排查。
            </p>
            {this.state.message && (
              <pre className="rounded-xl bg-[var(--surface-1)] p-3 text-left text-[11.5px] text-[var(--ink-tertiary)] overflow-x-auto">
                {this.state.message}
              </pre>
            )}
            <div className="flex flex-wrap items-center justify-center gap-2.5 pt-1">
              <button
                type="button"
                onClick={() => window.location.reload()}
                className="btn-primary !h-9 !px-4"
              >
                重新加载工作台
              </button>
              <a href="/?demo=1" className="btn-secondary !h-9 !px-4">
                进入交互演示模式
              </a>
            </div>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <AppErrorBoundary>
      <App />
    </AppErrorBoundary>
  </React.StrictMode>
);
