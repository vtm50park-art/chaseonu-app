window.HOUSE_LOOKS = {
  "who": {"name":"차선우","call":"본부장님","face":"/static/face/face-192.png","full":"/static/face/full.webp"},
  "default": {"theme":"lobby","accent":"","bg":{"kind":"scene","url":"","dim":0,"blur":0},"font":"pretendard","scale":1,"density":"normal","radius":14,"motion":"full","name":"차선우","avatar":"","greeting":"","layout":"side","css":""},
  "themes": {
    "lobby":   {"label":"로비","light":false,"bg":"#0c0e11","side":"#090b0d","up":"#15181c","up2":"#1e2227","line":"#292e34","line2":"#40474f","ink":"#efece6","dim":"#aeb0b2","accent":"#d3a86c","scene":"lobby"},
    "day":     {"label":"한낮","light":true,"bg":"#eff1f3","side":"#e5e8eb","up":"#ffffff","up2":"#dfe3e7","line":"#d2d7dc","line2":"#aab1b9","ink":"#14171b","dim":"#4d535b","accent":"#8a5a1c","scene":"day"},
    "drive":   {"label":"밤길","light":false,"bg":"#090b14","side":"#06080f","up":"#121625","up2":"#1b2134","line":"#262d44","line2":"#414b6b","ink":"#eef0f7","dim":"#a9b0c4","accent":"#ff7a45","scene":"drive"},
    "gallery": {"label":"화랑","light":true,"bg":"#f7f7f6","side":"#ffffff","up":"#ffffff","up2":"#ebebe9","line":"#dcdcd9","line2":"#9b9b97","ink":"#0c0c0c","dim":"#515150","accent":"#101010","scene":"gallery"},
    "garden":  {"label":"온실","light":false,"bg":"#07160f","side":"#05100b","up":"#0f2219","up2":"#183126","line":"#21402f","line2":"#3c6650","ink":"#ecf4ea","dim":"#a7bdae","accent":"#c6e08a","scene":"garden"},
    "theatre": {"label":"극장","light":false,"bg":"#17060a","side":"#100407","up":"#260c13","up2":"#36131c","line":"#481c27","line2":"#743443","ink":"#f8ebe3","dim":"#cfaeac","accent":"#f1d9b5","scene":"theatre"},
    "drafting":{"label":"설계실","light":false,"bg":"#0b0f16","side":"#080b11","up":"#131a25","up2":"#1c2634","line":"#263247","line2":"#465a7c","ink":"#eef2f8","dim":"#a9b4c5","accent":"#e2b266","scene":"drafting"}
  },
  "scenes": {"lobby":"로비","day":"한낮","drive":"밤길","gallery":"화랑","garden":"온실","theatre":"극장","drafting":"설계실"},
  "fonts": {"pretendard":"프리텐다드","system":"기기 글꼴","serif":"명조","mono":"고정폭"},
  "density": {"tight":"촘촘하게","normal":"보통","wide":"넉넉하게"},
  "motion": {"off":"없이","calm":"잔잔하게","full":"부드럽게"},
  "layout": {"side":"왼쪽 목록","right":"오른쪽 목록","wide":"목록 숨김"},
  "presets": [
    {"id":"p-lobby","name":"로비","look":{"theme":"lobby","accent":"","bg":{"kind":"scene","url":"","dim":0,"blur":0},"font":"pretendard","scale":1,"density":"normal","radius":14,"motion":"full","layout":"side"}},
    {"id":"p-drive","name":"밤길","look":{"theme":"drive","accent":"","bg":{"kind":"scene","url":"","dim":0,"blur":0},"font":"pretendard","scale":1,"density":"normal","radius":22,"motion":"full","layout":"wide"}},
    {"id":"p-gallery","name":"화랑","look":{"theme":"gallery","accent":"","bg":{"kind":"scene","url":"","dim":0,"blur":0},"font":"pretendard","scale":1.05,"density":"wide","radius":0,"motion":"calm","layout":"side"}},
    {"id":"p-garden","name":"온실","look":{"theme":"garden","accent":"","bg":{"kind":"scene","url":"","dim":0,"blur":0},"font":"pretendard","scale":1,"density":"wide","radius":26,"motion":"calm","layout":"right"}},
    {"id":"p-theatre","name":"극장","look":{"theme":"theatre","accent":"","bg":{"kind":"scene","url":"","dim":0,"blur":0},"font":"serif","scale":1.08,"density":"normal","radius":6,"motion":"full","layout":"wide"}},
    {"id":"p-drafting","name":"설계실","look":{"theme":"drafting","accent":"","bg":{"kind":"scene","url":"","dim":0,"blur":0},"font":"pretendard","scale":0.94,"density":"tight","radius":2,"motion":"off","layout":"side"}}
  ]
};
