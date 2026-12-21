import React from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import { QueryClientProvider } from '@tanstack/react-query';
import { AppQueryClient } from '@/api/queryClient';
import { App } from '@/App';
import { applyTheme, initialTheme } from '@/lib/theme';
import './style.css';
applyTheme(initialTheme());
const queryClient = new AppQueryClient();
ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode><QueryClientProvider client={queryClient}><BrowserRouter><App /></BrowserRouter></QueryClientProvider></React.StrictMode>,
);
