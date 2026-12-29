# 보관함 · 보기와 읽기 · 긴 글 — 약속

## 보관함 (만든 것과 받은 것이 저절로 자리를 찾는다)
| 길 | 하는 일 |
|---|---|
| GET /api/archive?q=&kind=&day=&tag=&tool=&cursor= | 찾기 `{items:[{id,kind,title,thumb,time,tags,tool,model,from,size}],cursor}` |
| GET/PATCH /api/archive/{id} · POST …/open(폴더 열기) · …/trash · …/restore | 자세히·이름표·되돌리기 |
| GET/POST /api/shelves | 책꽂이(작업 이름·인물·장면으로 묶음, 저절로 묶고 손으로도) |
- 파일은 알아보기 쉬운 폴더에: `보관함/사진|영상|소리|글|문서|받은 것/2026-12/날짜_제목_번호`. 같은 파일은 한 번만.
- 들어올 때마다 이름·한 줄 설명·이름표를 붙인다(한가할 때, 답을 늦추지 않게). 말로 찾는다: 「지난주에 만든 빨간 드레스 런웨이 영상 찾아 줘」. 대화·프롬프트·글 속 말로도 찾힌다. 찾은 것은 바로 작업대나 사진관으로.

## 보기와 읽기
- 링크 하나로 영상 보기: 유튜브·쇼츠·인스타·틱톡·영상 주소. 제목·설명·자막 받기 → 자막이 없으면 받아쓰기 → 장면 바뀌는 곳마다 그림 뽑아 보는 두뇌로 → 시각이 붙은 정리(무슨 이야기, 컷 길이, 카메라, 빛, 색, 소리, 훅, 따라 할 점). 컷 표로 뽑아 바로 작업대로.
- 올린 사진(여러 장)·영상·소리도 같은 방식.
- PDF: 글 뽑기 → 글이 없는 쪽(스캔)은 그림으로 떠서 읽기 → 표와 그림도. 몇백 쪽도 쪽 번호를 달아 답한다. 워드·엑셀·파워포인트·한글(hwpx)·텍스트도 읽는다.
- 긴 것은 나눠 읽고 이어 붙인다. 읽는 동안 화면에 몇 쪽/몇 분째인지 보이고 대화는 그대로 된다.
- 길: POST /api/look {url|file, ask} → `{job}` · GET /api/look/{id} · 흐름은 /api/events 의 `look`. 두뇌 도구 `watch` `read_doc` `archive_find`.

## 긴 글 (소설·대본·책)
| 길 | 하는 일 |
|---|---|
| GET/POST /api/books · GET/PATCH/DELETE /api/books/{id} | 작품 `{id,title,kind,bible,outline,chapters:[{id,title,state,words}]}` |
| POST /api/books/{id}/write {chapter,ask} · /stop | 이어 쓰기(흐름) |
| GET/PUT /api/books/{id}/chapters/{cid} · …/versions | 글·판 되돌리기 |
| POST /api/books/{id}/export {fmt:"docx"|"epub"|"pdf"|"txt"} | 내보내기 |
- 짜임: 설정집(인물·말투·세계·규칙·떡밥) → 전체 줄거리 → 장마다 장면표 → 본문 → 앞뒤 맞춤 살피기. 두뇌의 기억 길이를 넘는 글도 설정집·앞 장 요약·바로 앞 원문을 추려 넣어 끊김 없이 이어 쓴다. 수십만 자까지.
- 한 장을 여러 번에 이어 써도 이음매가 보이지 않고, 중간에 끊겨도 쓴 데까지 남는다. 문체 고정(본보기 글을 주면 결을 따름), 되풀이 표현 살피기, 고친 곳만 다시 쓰기, 분량 정하기.
- 작품에서 바로 장면 그림·영상 컷 표로 넘긴다.
