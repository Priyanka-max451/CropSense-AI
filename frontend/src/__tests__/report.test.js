import { generateReportHTML, downloadPDF } from '../reportUtils';
import { describeApiError } from '../api';
import { makeTranslator } from '../i18n/LanguageContext';
import { expect, test, vi } from 'vitest';

const sample = {
  id: 'abc-123', timestamp: '2026-01-01T10:00:00Z', location: 'Mysuru <script>', latitude: 12.3, longitude: 76.6,
  soil_type: 'Black', soil_confidence: 0.91, soil_alternatives: [{ soil_type: 'Red', probability: 0.05 }],
  N: 249.7, P: 46.8, K: 180.4, npk_unit: 'kg/ha (available nutrient)', npk_source_type: 'regional_proxy', npk_is_measured: false,
  npk_reference_place: 'Mysuru', npk_district: 'Mysuru', npk_distance_km: 1.2, npk_source_note: 'proxy: Hassan',
  temperature: 26.1, humidity: 70, rainfall: 95.2, rainfall_definition: 'Total precipitation over the past 30 days',
  ph: 6.8, ph_source: 'ISRIC SoilGrids', weather_source: 'Open-Meteo', weather_retrieved_at: '2026-01-01T10:00:00Z',
  warnings: ['Some inputs are outside the range seen in training: N=249.7'],
  crops: [
    { name: 'Cotton', confidence: 0.55, confidence_level: 'strong', season: 'Kharif', water_need: 'Medium',
      msp: { value: 7121, commodity: 'Cotton (Medium Staple)', season: 'KMS 2024-25' },
      explanation: { summary: '6 of 7 inputs are within range', soil_compatibility: { level: 'common' },
        factors: [{ status: 'within' }, { status: 'above' }] } },
    { name: 'Maize', confidence: 0.3, confidence_level: 'moderate', msp: null },
    { name: 'Chickpea', confidence: 0.15, confidence_level: 'low' },
  ],
};

test('report contains every required section and real values', () => {
  const html = generateReportHTML(sample);
  ['CropSense AI', '249.7 kg/ha', '95.2 mm', '6.80', 'Cotton', 'Maize', 'Chickpea', '₹7,121', 'regional proxy',
   'Open-Meteo', 'past 30 days', 'outside the range', 'Agronomic disclaimer', 'abc-123', '12.300000']
    .forEach(s => expect(html).toContain(s));
  expect(html).toContain('Not available');            // Maize has no MSP: labelled, not invented
});

test('report escapes HTML from data', () => {
  const html = generateReportHTML(sample);
  expect(html).not.toContain('Mysuru <script>');
  expect(html).toContain('Mysuru &lt;script&gt;');
});

test('report tolerates missing fields', () => {
  const html = generateReportHTML({ crops: [{}], timestamp: '2024-01-01T00:00:00' });
  expect(html).toContain('N/A');
  expect(html).not.toContain('undefined');
  expect(html).not.toContain('NaN');
});

test('downloadPDF handles a blocked pop-up', () => {
  const open = vi.spyOn(window, 'open').mockReturnValue(null);
  const alert = vi.spyOn(window, 'alert').mockImplementation(() => {});
  expect(downloadPDF(sample)).toBe(false);
  expect(alert).toHaveBeenCalled();
  open.mockRestore(); alert.mockRestore();
});

test('API errors map to clear messages by code', () => {
  const t = makeTranslator('en');
  expect(describeApiError({}, t).code).toBe('network');
  expect(describeApiError({ code: 'ECONNABORTED' }, t).code).toBe('timeout');
  const miss = describeApiError({ response: { status: 422, data: { code: 'missing_inputs', detail: { missing: { ph: 'down' } } } } }, t);
  expect(miss.missing).toEqual({ ph: 'down' });
  const big = describeApiError({ response: { status: 413, data: { code: 'file_too_large' } } }, t);
  expect(big.message).toMatch(/8 MB/);
  const blur = describeApiError({ response: { status: 400, data: { code: 'non_soil_image', message: 'Image too blurry' } } }, t);
  expect(blur.message).toBe('Image too blurry');
  expect(describeApiError({ response: { status: 503, data: { code: 'model_unavailable' } } }, t).message)
    .toMatch(/not available/);
});

test('withheld (blocked) results are labelled as unvalidated in the report', () => {
  const blocked = { ...sample, recommendation_status: 'blocked', crops: [], unvalidated_crops: sample.crops,
    input_assessment: { status: 'blocked', message: 'Inputs are far outside the training data.',
      features: [{ feature: 'N', value: 370, unit: 'kg/ha', training_min: 5.53, training_max: 153.79,
                   severity: 'extreme', source_label: 'Your soil test (entered by you)' }] } };
  const html = generateReportHTML(blocked);
  expect(html).toContain('Unvalidated model output');
  expect(html).toContain('Withheld');
  expect(html).toContain('far outside');
  expect(html).toContain('370 kg/ha');
});
