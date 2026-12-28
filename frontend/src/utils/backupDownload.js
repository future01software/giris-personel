import axios from 'axios';

const API = `${process.env.REACT_APP_BACKEND_URL}/api`;

// Acil durum Excel yedeğini indirir. kind: 'full' (yönetici) | 'security' (güvenlik sürümü)
export async function downloadBackupExcel(kind = 'full') {
  const path = kind === 'security' ? '/personnel/export/excel/guvenlik' : '/personnel/export/excel';
  const response = await axios.get(`${API}${path}`, { responseType: 'blob' });
  const disposition = response.headers['content-disposition'] || '';
  const match = disposition.match(/filename="?([^"]+)"?/i);
  const prefix = kind === 'security' ? 'Clear2Work_Guvenlik' : 'Clear2Work_Acil_Durum';
  const filename = match?.[1] || `${prefix}_${new Date().toISOString().slice(0, 10)}.xlsm`;
  const url = URL.createObjectURL(response.data);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}
