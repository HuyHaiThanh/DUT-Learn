import '@testing-library/jest-dom/vitest';
import { cleanup } from '@testing-library/react';
import { afterEach } from 'vitest';
// jsdom does not implement scrolling; route changes scroll to the top (App useRouteFocus).
window.scrollTo = () => {};
afterEach(cleanup);
