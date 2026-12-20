import { Component } from 'react';
import type { ErrorInfo, ReactNode } from 'react';
import { Alert, Button, Card } from './ui';

interface ErrorBoundaryProps {
  children: ReactNode;
  title?: string;
}

interface ErrorBoundaryState {
  error: Error | null;
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('CoreBase UI error boundary caught:', error, info.componentStack);
  }

  handleRetry = () => {
    this.setState({ error: null });
  };

  handleReload = () => {
    window.location.reload();
  };

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;

    return (
      <div className="p-6 flex items-center justify-center min-h-[260px]">
        <Card className="max-w-lg w-full p-5 space-y-4">
          <div className="space-y-1">
            <h2 className="text-base font-semibold text-ink">
              {this.props.title ?? 'Something went wrong'}
            </h2>
            <p className="text-xs text-ink-muted">
              An unexpected error occurred while rendering this view. You can retry or reload the
              page.
            </p>
          </div>
          <Alert>{error.message || 'Unexpected application error.'}</Alert>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={this.handleRetry}>
              Try again
            </Button>
            <Button variant="primary" onClick={this.handleReload}>
              Reload
            </Button>
          </div>
        </Card>
      </div>
    );
  }
}
