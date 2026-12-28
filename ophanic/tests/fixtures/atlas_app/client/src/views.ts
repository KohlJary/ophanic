import { registerView } from './registry';
import { SettingsView } from './Settings';

registerView({ id: 'settings', label: 'Settings', View: SettingsView });
