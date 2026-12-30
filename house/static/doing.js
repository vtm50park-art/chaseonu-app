// 지금 무엇을 하는지 한마디로. 도구 이름 → 하는 일. 위에서부터 먼저 맞는 것을 쓴다. 새 도구는 여기 한 줄 더한다.
const T = [
  [/^browser_(look|scroll|wait)/, '화면 보는 중', 'g'], [/^browser_(click|select|key|drag|dialog)/, '화면 누르는 중'], [/^browser_type/, '글자 넣는 중'], [/^browser_upload/, '파일 올리는 중'], [/^browser_/, '사이트 여는 중', 'g'],
  [/^(web_search|store_search|model_find|brain_find|archive_find|memory_find|method_find|list_files|lora_list|shelf_list|\w+_list\w*)$/, '탐색하는 중', 'g'],
  [/^(fetch_url|read_doc|read_file|method_read|drive_read|gmail_read)$/, '자료 모으는 중', 'g'], [/^watch$/, '영상 · 링크 보는 중', 'g'],
  [/^book/, '집필하는 중'], [/^bench_export/, '영상 내보내는 중'], [/^bench_shots|^(studio|comfy|make)_video|(text|image|omni)\w*_video|generate_video|video_recast|avatar_video/, '영상 만드는 중'],
  [/^(bench|motion)_|^video_|^audio_loudnorm|^image_concat/, '편집하는 중'], [/^(studio_change|comfy_edit)|^image_(crop|resize|convert)|image_to_image/, '그림 고치는 중'], [/^(studio_make|comfy_image|draw_)|generate_image|text_to_image/, '그림 그리는 중'], [/^studio_compare/, '견주는 중'],
  [/music/, '음악 만드는 중'], [/tts|speech|voice|sound|generate_audio/, '소리 만드는 중'], [/transcribe/, '받아 적는 중'], [/^(store_get|result_download|drive_download|comfy_setup|comfy_install|brain_model)/, '내려받는 중'], [/_upload$/, '파일 올리는 중'],
  [/^way_learn/, '보고 익히는 중', 'g'], [/^way_do/, '따라 하는 중'],
  [/^pc_write/, '파일 쓰는 중'], [/^pc_run/, 'PC 에서 일하는 중'], [/^learn_add/, '배우는 중'], [/^look_/, '방 꾸미는 중'], [/^self_|^tool_make/, '도구 손보는 중'],
];
const hit = t => T.find(x => x[0].test(t.name || ''));
export const doingOf = t => { const h = hit(t); return h ? h[1] : (t.label || '도구') + ' 하는 중'; };
export const gathers = t => { const h = hit(t); return !!h && h[2] === 'g'; };
export const span = s => { s = Math.max(0, Math.floor(s)); const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60; return h ? `${h}시간 ${m}분` : m ? `${m}분 ${String(s % 60).padStart(2, '0')}초` : `${s}초`; };
const LONG = /소설|이야기|동화|대본|시나리오|원고|에세이|수필/, WRITE = /써|쓰|적어|지어|집필|이어/;
// 답 하나의 지금: 도구가 돌면 그 일, 글이 나오면 답변(긴 글이면 집필), 생각이면 생각(자료를 모은 뒤면 취합).
export function doing(m, now, asked) {
  const ts = (m && m.tools) || [], on = ts.filter(t => t.state === 'start');
  if (on.length) { const t = on[on.length - 1]; return { say: doingOf(t), more: String(t.summary || '').replace(/\s+/g, ' ').slice(0, 80), key: 't' + ts.indexOf(t) }; }
  if (now === 'text') return { say: LONG.test(asked) && WRITE.test(asked) ? '집필하는 중' : '답변하는 중', more: '', key: 'x' + ts.length };
  return { say: ts.length && gathers(ts[ts.length - 1]) ? '자료 취합하는 중' : '생각하는 중', more: '', key: 'k' + ts.length };
}
