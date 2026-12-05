import React, { Component, type ErrorInfo, type ReactNode } from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import './index.css'

type BoundaryState = { error: Error | null };

class AppErrorBoundary extends Component<{ children: ReactNode }, BoundaryState> {
  state: BoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): BoundaryState {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('SokoSweep dashboard failed to render', error, info.componentStack);
  }

  render() {
    if (this.state.error) {
      return <main style={{ minHeight: '100vh', padding: 24, background: '#06090d', color: '#e6ebf1', fontFamily: 'system-ui, sans-serif' }}>
        <section style={{ maxWidth: 680, margin: '10vh auto', padding: 24, border: '1px solid #20262e', borderRadius: 12, background: '#0c1015' }}>
          <p style={{ color: '#fbbf24', fontSize: 12, letterSpacing: 2, textTransform: 'uppercase' }}>Dashboard render error</p>
          <h1 style={{ fontSize: 24, margin: '12px 0' }}>Signals could not be displayed</h1>
          <p style={{ color: '#94a0b1', lineHeight: 1.6 }}>The app caught a rendering error instead of leaving this page blank. Reload the page; if the issue continues, check the browser console for the error details.</p>
          <pre style={{ marginTop: 12, padding: 12, overflowX: 'auto', borderRadius: 6, background: '#06090d', color: '#fca5a5', whiteSpace: 'pre-wrap' }}>{this.state.error.message}</pre>
          <button onClick={() => window.location.reload()} style={{ marginTop: 20, padding: '10px 14px', borderRadius: 6, border: '1px solid #34d39966', background: '#34d39918', color: '#6ee7b7', cursor: 'pointer' }}>Reload dashboard</button>
        </section>
      </main>;
    }
    return this.props.children;
  }
}

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <AppErrorBoundary><App /></AppErrorBoundary>
  </React.StrictMode>,
)
