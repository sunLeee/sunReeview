# 데이터 계약 개정안 (contract-amendments)

## 1. 결론

계약 모호점 66건 중 36건은 G1 동결 전에 `data-contract.md`를 고쳐야 합니다. 3건(CI-13, CI-18, CI-42)은 소유자가 먼저 선택해야 합니다. 나머지 30건은 동결을 막지 않는 문구 보강이거나 이미 맞는 항목입니다. 대부분은 구현이 합리적이므로 계약을 코드에 맞춥니다. 코드를 함께 고쳐야 하는 항목은 CI-11, CI-17, CI-25, CI-29, CI-33, CI-38 여섯 건입니다. 적대적 검증은 66건 모두에서 끝났습니다. 22건은 confirmed, 44건은 revised이고 기각(refuted)은 없습니다. 미검증 항목은 없습니다. G01 묶음 열 건의 검증은 8건을 수정했고 CI-13은 소유자 결정 항목으로 유지했습니다. O03 측정은 계약 6.4의 `fac: FSRS이면 0`이 틀렸음을 보였습니다. 이 문서는 제안입니다. `data-contract.md`는 아직 수정하지 않았습니다.

반영 상태: 66건 모두 data-contract.md 에 반영(2026-12-17)

읽는 법입니다.

- old_text는 현재 계약 원문입니다. new_text는 채택한 개정 문구입니다.
- 검증이 `revised`이면 검증이 고친 값(corrected)을 채택했습니다.
- 검증 결과가 없는 항목이 있으면 제안 원문을 그대로 쓰고 "미검증"으로 표시합니다. 지금은 없습니다.
- 구현 선택이 정답이라는 확신이 없는 곳은 "추측입니다:"로 시작합니다.
- 코드 문법이 불가피한 의사코드만 `text` 블록으로 둡니다.

## 2. 현재 상태 요약

| 항목 | 건수 |
|---|---|
| 전체 계약 모호점 | 66 |
| 검증 완료 | 66 |
| 검증 verdict: confirmed | 22 |
| 검증 verdict: revised | 44 |
| 검증 verdict: refuted | 0 |
| 미검증 (검증 결과 없음) | 0 |
| freeze_blocking = true | 36 |
| freeze_blocking = false | 30 |
| 동결 차단이면서 미검증 | 0 |
| 소유자 결정 필요 (owner_decision_needed) | 3 |

resolution_kind별 건수입니다. 검증이 고친 값 기준입니다.

| resolution_kind | 건수 | CI id |
|---|---|---|
| contract_edit_to_match_code | 51 | 아래 종류에 속하지 않는 나머지 항목 |
| editorial_only | 4 | 01, 19, 27, 52 |
| owner_decision_needed | 3 | 13, 18, 42 |
| contract_edit_plus_small_code_fix | 1 | 11 |
| contract_edit_plus_ref_fold_update | 2 | 29, 33 |
| contract_edit_with_new_code | 1 | 25 |
| contract_edit_plus_code_fix | 1 | 38 |
| editorial_with_code_fix | 1 | 17 |
| already_consistent | 2 | 40, 54 |
| 합계 | 66 | |

주의입니다. CI-18은 제안이 owner_decision_needed였고 검증도 같은 종류로 유지했습니다. CI-17은 검증이 editorial_only에서 editorial_with_code_fix로 바꿨습니다. CI-24는 editorial_only에서 contract_edit_to_match_code로 바뀌었습니다.

묶음별 건수입니다.

| 묶음 | 주제 | 건수 | 검증 | 동결 차단 |
|---|---|---|---|---|
| G01 | id, 경로, 파일 이름 (4.2-4.3) | 10 | 10 | 6 |
| G02 | 이벤트 줄 형식과 파서 (6.1-6.2) | 7 | 7 | 6 |
| G03 | rev, after, ovr 필드 (6.3-6.5) | 3 | 3 | 3 |
| G04 | undo와 cfg (6.6-6.7) | 6 | 6 | 4 |
| G05 | 롤오버, 한도, writer (6.9-6.10) | 9 | 9 | 3 |
| G06 | 접기 알고리즘 (7.2-7.8) | 8 | 8 | 3 |
| G07 | 재구축, 캐시, verify, digest (8.2-8.4) | 11 | 11 | 3 |
| G08 | 동기화와 장치 fork (9.4-9.6) | 3 | 3 | 1 |
| G09 | 프로필, 동의, 서버 검증 (5.3, 10.2, 11.2) | 5 | 5 | 4 |
| G10 | course.json, roster.yml (5.1-5.2) | 4 | 4 | 3 |

## 3. G1 동결 게이트에 미치는 영향

동결 전에 닫아야 하는 항목은 36건입니다. 모두 파일 형식, id, 정렬, 해시 입력, 거부 코드 중 하나를 바꿉니다.

### 3.1 freeze_blocking 항목

| CI | 묶음 | 계약 절 | 내용 | 검증 |
|---|---|---|---|---|
| CI-12 | G01 | 4.2 | 파생 id 해시 입력과 이름공간 | revised |
| CI-13 | G01 | 4.2 | cloze 번호 상한 (소유자 결정) | confirmed |
| CI-14 | G01 | 4.4 | alias 해석 순서와 깊이 | revised |
| CI-49 | G01 | 4.2 | media 충돌 해시 대상과 규칙 | revised |
| CI-50 | G01 | 4.2 | 예약 이름 범위와 추가 거부 목록 | revised |
| CI-53 | G01 | 4.3 | tags 정렬과 노트 파일 바이트 | revised |
| CI-02 | G02 | 6.1 | 줄 크기에 LF 포함, E_SIZE | revised |
| CI-03 | G02 | 6.5 | ovr 표의 pe와 after 순서 | confirmed |
| CI-04 | G02 | 6.1 | 엄격 파서와 관대 파서 | revised |
| CI-06 | G02 | 6.1 | 읽을 때도 6자리 반올림 | revised |
| CI-07 | G02 | 6.3 | null과 생략은 다른 바이트 | revised |
| CI-24 | G02 | 11.2 | V04에서 줄 크기를 V10으로 이동 | revised |
| CI-08 | G03 | 6.3 | (*) 필드 읽기 규칙 | revised |
| CI-09 | G03 | 6.4 | 값 범위 6.4.1절 신설 | revised |
| CI-10 | G03 | 6.5 | ovr op별 허용 키 | revised |
| CI-11 | G04 | 6.6, V09 | undo 중복 거부 범위 | revised |
| CI-16 | G04 | 6.7 | cfg val null 허용 | confirmed |
| CI-31 | G04 | 6.6 | td는 대상 장치 | revised |
| CI-33 | G04 | 7.3 | cfg app null은 항목 삭제 | revised |
| CI-15 | G05 | 6.9 | 롤오버 경계 | revised |
| CI-20 | G05 | 6.9 | part 번호와 99번 포화 | revised |
| CI-64 | G05 | 11.3 | part 파일 E_SIZE 경계 | revised |
| CI-32 | G06 | 7.3 | tag 대상의 note alias | revised |
| CI-34 | G06 | 7.3, 7.5 | learn 버킷 count와 digest | revised |
| CI-35 | G06 | 7.3 | (*) 필드 없는 줄의 counter | revised |
| CI-36 | G07 | 8.4 | digest 바이트 형식 | revised |
| CI-61 | G07 | 8.4 | digest 입력 범위 | revised |
| CI-63 | G07 | 6.6, V09 | td undo 대상 부재의 L1 판정 | revised |
| CI-18 | G08 | 9.6 | fork 처리와 undo (소유자 결정) | revised |
| CI-41 | G09 | 11.2 | V11 rev 거부 코드 E_STALE | confirmed |
| CI-42 | G09 | 5.3 | sync.epoch 규칙 (소유자 결정) | revised |
| CI-43 | G09 | 11.2 | V13 검사 순서 | confirmed |
| CI-45 | G09 | 5.3 | consent.items 부분집합 | confirmed |
| CI-46 | G10 | 5.1 | course.json 값 규칙 | revised |
| CI-47 | G10 | 14.2 | 엄격과 관대 모드 표 | revised |
| CI-48 | G10 | 5.2 | roster.yml 문법 부분집합 | revised |

### 3.2 소유자 결정 항목

소유자 결정은 세 건입니다. 선택지는 8절에 있습니다.

- CI-13: cloze 번호 상한을 500으로 줄일지 999로 둘지 정합니다.
- CI-18: fork 때 전송한 줄을 되돌리는 undo를 어떻게 보존할지 정합니다.
- CI-42: `sync.epoch` 증가 규칙을 엄격하게 둘지 단조 증가로 풀지 정합니다.

### 3.3 함께 적용해야 하는 묶음

한쪽만 적용하면 계약이 스스로 충돌합니다.

- CI-02와 CI-24는 한 쌍입니다. 규칙 2의 E_SIZE와 V04의 E_SCHEMA가 충돌하지 않게 합니다.
- CI-15와 CI-64는 6.9(writer)와 11.3(검증기)을 한 번에 정합니다. CI-19는 예시입니다.
- CI-16과 CI-33은 같은 결정을 6.7과 7.3에 반영합니다. 7.2 표의 app 행도 함께 고칩니다.
- CI-34, CI-35, CI-36, CI-61은 8.4 digest 입력을 함께 바꿉니다. 한 번에 소유자가 확인합니다.
- CI-11, CI-31, CI-63은 V09의 수락 범위를 정합니다. 11.2 V09 행을 한 번만 고칩니다.
- CI-46, CI-47, CI-48은 14.2와 5.1과 5.2가 서로 가리킵니다. 같은 변경에 넣습니다.
- CI-04와 CI-47은 엄격/관대 정의가 겹칩니다. 용어와 기본값 문구를 같게 씁니다.
- CI-07과 CI-08은 6.3 각주를 함께 고칩니다. 같은 각주에 문단을 합칩니다.
- CI-09의 6.4.1은 CI-06의 6.1 규칙 8과 겹칩니다. 6.4.1은 6.1을 가리키게 줄입니다.

### 3.4 미검증 차단 항목

미검증 차단 항목은 없습니다. G01 묶음의 CI-12, CI-13, CI-14, CI-49, CI-50, CI-53은 모두 검증을 받았습니다. CI-13은 confirmed이고 나머지 다섯 건은 revised입니다. 남은 확인은 두 가지입니다. CI-12의 원본 키 문자열은 importer 명세(S02)에서 정해야 합니다. CI-52의 `ß`와 `ss` 불일치는 CI-49 묶음이 닫아야 합니다.

## 4. O03 절: FSRS 켬/끔에서 after 필드 측정

### 4.1 결론

계약 6.4의 `fac: FSRS이면 0`은 틀렸습니다. FSRS를 켜도 졸업한 카드의 `fac`는 SM-2 규칙을 그대로 따릅니다. 0은 한 번도 졸업하지 않은 카드와 forget 직후에만 나옵니다. `left`는 남은 단계 수만 담습니다. 이 측정은 oracle(anki 26.11)에서 얻었습니다.

### 4.2 측정 방법

- 환경은 macOS arm64, 저장소 venv의 Python 3.11, `ANKI_TEST_MODE=1`입니다. FSRS 파라미터는 기본값입니다.
- 4개 상태, 4개 평점, FSRS 켬/끔 조합과 단계 변형을 합해 72회 측정했습니다. 회마다 새 Collection을 썼습니다.
- 별도 스크립트 5개로 revlog factor, 경과일 보정, 옛 left 인코딩, 1일 단계, filtered deck, forget을 확인했습니다.
- 스크립트는 저장소 밖 임시 디렉터리에 두었고 실행 뒤 지웠습니다. `git status`는 깨끗합니다.
- 소스는 읽기만 했습니다. `/tmp/anki-src/repo/rslib/src/scheduler/answering/{review,learning,relearning,revlog}.rs`, `card/mod.rs:126,222`, `scheduler/filtered/card.rs:27-47`입니다.

### 4.3 측정 표

`ty`와 `qu`는 Anki 값입니다. 날짜는 `today`에서 더한 일 수입니다. 시간은 답변 시각에서 더한 초입니다.

| 시나리오 | FSRS | 평점 | 이전 상태 | after.fac | after.left | after.due | 이후 상태와 revlog |
|---|---|---|---|---|---|---|---|
| (a) 새 카드 첫 복습 (learn 1m 10m) | 끔 | Again | ty0 qu0 due=pos(1) | 0 | 2 | qu1 now+60s | ty1 qu1 ivl0. revlog (ease,type,ivl,lastIvl,factor)=(1,0,-60,0,0) |
| (a) 새 카드 첫 복습 | 켬 | Again | ty0 qu0 | 0 | 2 | qu1 now+60s | ty1 qu1. s=0.212 d=6.413. revlog factor=701 |
| (a) 새 카드 첫 복습 | 끔 | Good | ty0 qu0 | 0 | 1 | qu1 now+600s | ty1 qu1 ivl0. revlog factor=0 |
| (a) 새 카드 첫 복습 | 켬 | Good | ty0 qu0 | 0 | 1 | qu1 now+600s | ty1 qu1. s=2.3065 d=2.118. revlog factor=224 |
| (a) 새 카드 첫 복습 | 끔 | Easy | ty0 qu0 | 2500 | 0 | qu2 today+4 | ty2 qu2 ivl4. revlog factor=2500 |
| (a) 새 카드 첫 복습 | 켬 | Easy | ty0 qu0 | 2500 (0이 아닙니다) | 0 | qu2 today+8 | ty2 qu2 ivl8. s=8.2956 d=1.0. revlog factor=100 |
| (b) 학습 중 카드 | 끔 | Good | ty1 qu1 left1 | 2500 | 0 | qu2 today+1 | ty2 qu2 ivl1. revlog factor=2500 |
| (b) 학습 중 카드 | 켬 | Good | ty1 qu1 left1 fac0 | 2500 | 0 | qu2 today+2 | ty2 qu2 ivl2. s=2.3065 d=2.111. revlog factor=223 |
| (b) 학습 중 카드 | 켬 | Again | ty1 qu1 left1 | 0 | 2 | qu1 now+60s | ty1 qu1 reps2. s=0.7751 d=7.394. revlog factor=810 |
| (b) 학습 중 카드 | 켬 | Easy | ty1 qu1 left1 | 2500 | 0 | qu2 today+4 | ty2 qu2 ivl4. s=3.9461 d=1.0. revlog factor=100 |
| (c) 복습 카드 (새 카드 Easy 뒤) | 끔 | Good | ty2 ivl4 fac2500 | 2500 | 0 | qu2 today+10 | ty2 qu2 ivl10. revlog (3,1,10,4,2500) |
| (c) 복습 카드 | 켬 | Good | ty2 ivl8 fac2500 | 2500 (재현 확인) | 0 | qu2 today+9 | ty2 ivl9. dr=0.9 decay=0.154. revlog factor=100 |
| (c) 복습 카드 | 켬 | Hard | ty2 ivl8 fac2500 | 2350 | 0 | qu2 today+8 | s=8.2956 d=4.011. SM-2 공식(-150)이 그대로 적용됩니다. revlog factor=401 |
| (c) 복습 카드 | 켬 | Easy | ty2 ivl8 fac2500 | 2650 | 0 | qu2 today+13 | ivl13. s=13.0461 d=1.0 |
| (c) 복습 카드 (lapse) | 켬 | Again | ty2 ivl8 fac2500 | 2300 | 1 | qu1 now+600s | ty3 qu1 ivl3 lapses1. s=2.5625 d=7.027. revlog (1,1,-600,8,770) |
| (c) 복습 카드 (lapse, 대조) | 끔 | Again | ty2 ivl4 fac2500 | 2300 | 1 | qu1 now+600s | ty3 qu1 ivl1. revlog factor=2300 |
| (c') 같은 날 연속 답변 | 켬 | Good | ty2 ivl9 reps2 | 2500 | 0 | qu2 today+10 | ivl10 reps3. 경과 0일이라 s가 거의 변하지 않습니다 |
| (c'') last_review_time과 due를 8일 앞당김 | 켬 | Good | ty2 ivl8 | 2500 | 0 | qu2 today+39 | ivl39. s=38.9052. 날짜 변조라 현실과 다릅니다 |
| (c''') SM-2 이력 카드에서 FSRS를 켬 | 켬 | Good | ty2 fac2350 ivl5 | 2350 (유지) | 0 | qu2 today+9 | ivl9. 켜는 순간 ms가 생깁니다. revlog factor=434 |
| (c4) memory_state 없는 복습 카드 | 켬 | Good | ty2 ivl30 fac2500 ms=None | 2500 | 0 | qu2 today+31 | ivl31. s=30.0 d=6.083이 새로 생깁니다. revlog factor=665 |
| (d) 재학습 카드 | 켬 | Again | ty3 qu1 fac2300 left1 | 2300 | 1 | qu1 now+600s | ty3 ivl1. s=0.8552 d=9.008. revlog (1,2,-600,-600,990) |
| (d) 재학습 카드 | 켬 | Good | ty3 qu1 fac2300 left1 | 2300 | 0 | qu2 today+3 | ty2 ivl3. revlog (3,2,3,-600,768) |
| (d) 재학습 카드 | 켬 | Easy | ty3 qu1 fac2300 | 2300 | 0 | qu2 today+4 | ty2 ivl4. s=4.3538 d=6.019 |
| (d) 재학습 카드 | 끔 | Good | ty3 qu1 ivl1 fac2300 | 2300 | 0 | qu2 today+1 | ty2 ivl1. ms=None |
| 단계 변형 relearn=[10,1440] | 켬/끔 | Hard | ty3 qu1 left2 | 2300 | 2 | qu3 today+1 | ty3 qu3 (day-learn). 켬/끔이 같습니다 |
| 단계 변형 learn=[1,10,60,1440] | 끔 | Again, Good | ty0 qu0 | 0 | 4, 3 | qu1 now+60s, now+600s | ty1 qu1. 옛 인코딩의 1000 곱 항이 없습니다 |
| 단계 변형 learn=[1,1440] | 켬 | Good, Good | ty0 → ty1 qu3 | 0 → 2500 | 1 → 0 | qu3 today+1 → qu2 today+2 | ty1 qu3 → ty2 qu2 |
| cram (filtered, reschedule 끔) | 켬/끔 | Good | ty2 qu2 fac2500 | 2500 (card 불변) | 0 | 원래 due 유지 | revlog (3,3,0,-60,0). rk=3, fac=0. 켬/끔이 같습니다 |
| filtered (reschedule 켬) 학습 카드 | 켬 | Good | ty1 qu1 odid=1 due=-100000 | 2500 | 0 | qu2 today+2 | ty2 qu2 odid=0 odue=0. revlog type 1 |
| forget 직후 | 켬/끔 | 해당 없음 | ty2 fac2350 | 0 | 0 | qu0 due=pos(새 위치) | ty0 qu0 ivl0 ms=None. lrt와 dr, decay는 남습니다. revlog (0,4,0,5 또는 8,0) |

### 4.4 필드별 확인

| 필드 | 판정 | 요약 |
|---|---|---|
| ty | 맞음 | 0 new, 1 learning, 2 review, 3 relearning입니다. 새 카드는 Easy만 곧바로 ty2가 됩니다. suspend와 bury 상태의 ty는 측정하지 못했습니다. |
| qu | 맞음 | 모든 답변 결과가 0-3 안입니다. 1일 이상 단계는 qu3입니다. suspend(-1)와 bury(-2, -3)는 만들지 않았습니다. |
| due | 맞음, 변환 규칙 필요 | qu0는 position, qu1은 epoch 초입니다. qu2와 qu3은 컬렉션 생성일 기준 일 번호입니다. 계약은 `YYYY-MM-DD`이므로 변환 규칙(crt와 rollover)이 필요하고, 이번에 측정하지 않았습니다. |
| ivl | 맞음 | 양수는 일입니다. 새 카드와 학습 카드는 0입니다. revlog의 음수(-60, -600)는 초이고 6.3과 일치합니다. |
| fac | 계약이 틀림 | FSRS 켬에서도 졸업한 카드는 SM-2 규칙입니다. 시작 2500, Again -200(하한 1300), Hard -150, Easy +150, Good 유지입니다. 0은 ty0, ty1과 forget 직후입니다. 소스 근거는 `answering/review.rs:21`, `relearning.rs:22`입니다. |
| rev.fac (6.3) | after.fac와 다름 | FSRS 켬이고 memory_state가 있으면 `round(((D-1)/9+0.1)*1000)`입니다(`card/mod.rs:126`). 범위는 약 100-1100입니다. cram(rk=3)은 켬/끔 모두 0입니다. rk=3은 사실상 cram뿐입니다. |
| left | 계약이 모호함 | oracle은 남은 단계 수만 씁니다(관찰 0-4). 읽을 때 소스는 `% 1000`만 봅니다(`card/mod.rs:222`). 옛 packed 값 실험(2, 1002, 2002)은 모두 같은 다음 상태를 냈습니다. 계약 예시의 `left` 1001은 oracle이 만들지 않는 값입니다. |
| s, d | 맞음 | FSRS 켬이면 모든 답변 뒤 값이 있고 끔이면 None입니다. forget 뒤에는 None입니다. 가져온 카드도 첫 답변 뒤 값이 생깁니다. float32 수준 정밀도입니다. |
| dr, dec | 맞음, 반올림 규칙 필요 | FSRS 켬의 복습 카드는 dr=0.8999999761581421, decay=0.15399999916553497입니다. float32 값입니다. 끔에서는 None입니다. |
| lrt | 맞음 | 답변 시각이 들어갑니다. FSRS 끔에서도 설정됩니다. forget은 지우지 않습니다. |
| odue | 맞음 | 답변 뒤 항상 0입니다. 값이 없음을 null이 아니라 0으로 씁니다. |
| pos | 측정하지 못함 | `card.original_position`을 읽지 않았습니다. 추측입니다: 새 카드를 처음 답하면 소스(`answering/learning.rs`의 `new_position`)가 값을 채웁니다. 실행으로 확인하지 않았습니다. |

### 4.5 현재 계약

- 6.4 표는 `fac`를 "factor. FSRS이면 0"으로 씁니다(`data-contract.md:650`).
- 규칙 3은 `left`와 `fac`의 의미를 oracle로 확인한다고 미룹니다(`data-contract.md:662`).
- `left` 설명은 "Anki 인코딩"입니다. 예시 줄(`:740`, `:746`)은 `left` 1001을 씁니다.
- 13절 O03 행(`:2007`)은 "추측입니다"입니다.

### 4.6 현재 코드

- `after.fac`는 해석 없이 통과합니다. `src/sunreeview/events.py:468`은 정수 0-`FAC_MAX`(10000, `:64`)만 검사합니다.
- `left`는 0 이상 정수만 검사합니다(`events.py:469`). 스키마 `after.schema.json:47`, `rev.schema.json:96`도 같습니다.
- `fold.py:674`는 `after.fac`를 그대로 직렬화합니다. `fold.py:140`의 `is_cram`은 `rev.fac`를 씁니다.
- FSRS이면 `fac`가 0이어야 한다는 검사는 코드 어디에도 없습니다. oracle 값 2500과 2300을 코드가 그대로 받습니다.
- 시험 예시는 모두 `fac` 0입니다(`tests/spec/test_events.py:34-41`, `test_fold.py:57-64`, `tests/fixtures/records/events/*/*.jsonl`).

### 4.7 권고

계약을 측정값으로 고칩니다. 코드는 바꾸지 않아도 됩니다. 관련 deviation은 DV-18입니다.

old_text입니다.

> | `due` | int, str, null | 예 | `qu`가 0이면 position(int). 1이면 epoch 초(int). 2나 3이면 현지 날짜 `YYYY-MM-DD`(str) |
> | `ivl` | int | 예 | 일 단위 interval |
> | `fac` | int | 예 | factor. FSRS이면 0 |
> | `left` | int | 예 | 남은 learning 단계. Anki 인코딩을 따릅니다. |
>
> 3. `left`, `fac` 같은 숫자의 의미는 oracle로 확인합니다. 이 문서는 필드 이름과 타입만 고정합니다(13절의 O03).

new_text입니다.

> | `due` | int, str, null | 예 | `qu`가 0이면 position(int). 1이면 epoch 초(int). 2나 3이면 현지 날짜 `YYYY-MM-DD`(str). Anki의 일 번호는 날짜로 바꿔 씁니다. |
> | `ivl` | int | 예 | 일 단위 interval |
> | `fac` | int | 예 | Anki card의 factor입니다. FSRS 여부와 무관합니다. |
> | `left` | int | 예 | 남은 learning 단계 수입니다. 졸업하면 0입니다. |
>
> 3. `fac`는 FSRS를 켜도 0이 아닙니다. 졸업한 카드(`ty` 2, 3)는 SM-2 규칙으로 갱신합니다. 시작은 2500이고 Again은 -200(하한 1300), Hard는 -150, Easy는 +150, Good은 유지입니다. 재학습 카드는 lapse 때의 값을 유지합니다. 한 번도 졸업하지 않은 카드(`ty` 0, 1)와 forget 직후에는 0입니다. 이 규칙은 oracle(anki 26.11)에서 확인했습니다(O03, 2026-12-17).
> 3a. `left`는 남은 단계 수만 담습니다. 옛 Anki의 `단계 + 오늘 남은 단계*1000` 인코딩을 쓰지 않습니다. 읽을 때는 1000으로 나눈 나머지만 봅니다. 쓰는 쪽은 1000 미만 값만 냅니다.
> 3b. FSRS의 `rev.fac`(6.3)는 `after.fac`와 다릅니다. 난이도 `d`에서 `round(((d-1)/9+0.1)*1000)`으로 옵니다. 범위는 100 안팎에서 1100입니다. cram(`rk=3`)은 FSRS 여부와 무관하게 0입니다.
> 3c. `after.odue`는 filtered deck을 벗어난 답변 뒤에 항상 0입니다.

### 4.8 코드와 시험 영향

- `src/sunreeview/events.py`는 바꾸지 않습니다. `left`를 0-999로 좁히면 CI-09의 보수적 범위와 충돌합니다. 가져오기 입력의 옛 packed 값(1001)은 허용을 유지합니다.
- 시험 예시를 고칩니다. `tests/spec/test_events.py:34,35,40,41`, `tests/spec/test_fold.py:57,58,63,64`, 계약 `:740-747`의 fsrs6 줄입니다. `after.fac`를 2500이나 2300으로, `left` 1001을 1로 바꿉니다.
- `tests/fixtures/records/events/*/*.jsonl`과 `tests/golden/smoke/s4-result.json`이 연결되는지 먼저 확인합니다. golden 재생성이 필요한지는 확인하지 못했습니다.
- 새 oracle 시험을 권합니다. `tests/oracle/test_card_after.py`에서 FSRS 켬/끔과 네 상태의 `after.fac`, `left`를 단언합니다. `ANKI_TEST_MODE=1`과 `-m oracle` 규칙을 따릅니다.
- `docs/design/anki-port-plan-v2.md:3063`, `:3075`에 같은 구 문구가 있습니다. 같이 고치거나 폐기 대상인지 확인합니다.
- 13절 O03 행은 "확인(2026-12-17, anki 26.11, macOS arm64, Python 3.11 venv)"으로 고칩니다. O10(after 필드 전체 목록)은 열어 둡니다. `pos`는 미검증입니다.

### 4.9 신뢰도와 한계

신뢰도는 높음입니다. 측정한 상태와 평점의 `fac`, `left`, `due`, `ty`, `qu`는 72회 반복과 별도 스크립트 5개에서 같았고, 소스(`review.rs:21`, `relearning.rs:22`, `card/mod.rs:222`)와 일치합니다.

한계입니다.

- 플랫폼은 macOS arm64뿐입니다. Python은 3.11입니다. README가 확인한 3.12-3.14와 다릅니다.
- FSRS 파라미터는 기본값입니다. 최적화된 파라미터에서의 `fac`는 측정하지 않았습니다.
- 여러 날에 걸친 실제 복습 이력은 만들지 못했습니다. 같은 날 연속 답변과 날짜 보정만 썼습니다.
- 측정하지 못한 것은 `pos`, suspend와 bury 상태의 `qu`, set_due_date와 reposition의 `after`, 일 번호의 날짜 변환, TEST_MODE 밖의 학습 fuzz, Linux와 Windows입니다.

## 5. 묶음별 절

항목 형식입니다. 판정 줄에 검증 verdict, resolution_kind, 동결 차단 여부를 적습니다. 검증이 고친 점은 "검증 수정"에 둡니다.

### 5.1 G01 id, 경로, 파일 이름 규칙 (4.2-4.3)

G01의 열 건은 모두 적대적 검증을 받았습니다. CI-01과 CI-13은 confirmed이고 나머지 여덟 건은 revised입니다. revised 항목은 검증이 고친 값(corrected)을 채택했습니다. CI-27은 CI-01에 병합합니다.

#### CI-01 예시 장치 id의 정규식 위반

- 문제: 예시 `d-k3q7x2m9a4tb`의 `9`는 `^d-[a-z2-7]{12}$` 밖입니다. 계약 124, 734, 741, 746, 747, 1648, 1660, 1666줄(아홉 곳)에 있습니다. 근거는 `ids.py:40`, `tests/spec/test_ids.py:406`, 실행 출력 `is_device_id('d-k3q7x2m9a4tb') == False`입니다. 시험은 모두 `d-k3q7x2m6a4tb`를 씁니다.
- 판정: confirmed. editorial_only. 동결 차단 아님. 예시 문자열만 틀렸고 규칙과 코드는 맞습니다.
- 권고: 계약 전체에서 `d-k3q7x2m9a4tb`를 `d-k3q7x2m6a4tb`로 한 번에 바꿉니다(replace_all). 글자 수가 같아 124줄의 "약 23 byte" 계산은 그대로입니다. CI-27이 이 치환에 병합됩니다.
- old_text:

> 장치 `d-k3q7x2m9a4tb`의 `learners/1234567/events/d-k3q7x2m9a4tb/2026-12.jsonl` 예시입니다.

- new_text:

> 장치 `d-k3q7x2m6a4tb`의 `learners/1234567/events/d-k3q7x2m6a4tb/2026-12.jsonl` 예시입니다.

- 코드 영향: 신규 선택 시험 `tests/spec/test_contract_examples.py`가 계약 코드 블록의 id를 `ids.py` 정규식으로 검사합니다. `docs/design/anki-port-plan-v2.md` 3148-3160, 4047-4065줄도 같은 값을 바꿉니다.
- 신뢰도: high

#### CI-12 파생 id의 입력과 이름공간

- 문제: 4.2는 `field_id`, `template_id`의 생성식과 `notetype_id`, `deck_id`, `preset_id`의 이름공간 접두사를 정하지 않았습니다. import 장치 id의 apkg sha256이 hex 문자열인지 원시 바이트인지도 모호합니다. 구현은 `ids.py:257-266, 286-357`에서 `sha256('sunreeview/<종류>/v1\0' + notetype_key + 꼬리)`의 앞 4 byte hex를 씁니다. 이 값은 저장소에 영구히 남고 `test_ids.py:321-355`의 known-answer 시험이 고정합니다. 추측입니다: importer가 아직 없어 원본 키의 정확한 문자열은 정해지지 않았습니다(`derived_base32_id`는 `ids.py` 밖에서 호출되지 않습니다).
- 판정: revised. contract_edit_to_match_code. 동결 차단. 원본 키 형식은 importer 명세(S02)에서 동결 전에 정해야 합니다. 정하지 못하면 해당 문장을 18.1절 열린 항목으로 옮깁니다.
- 검증 수정: (1) 삽입 위치가 모호했습니다. 줄 전체가 "규칙입니다."인 줄이 계약에 여섯 개 있습니다. 4.2절 303줄, 코드 블록 뒤의 그 줄 앞으로 못박았습니다. (2) "한 notetype 안에서 id가 겹치면"은 코드와 달랐습니다. `assign_hex8_ids`는 field와 template을 따로 부르고 `used` 집합도 종류별입니다. "같은 종류 안에서"로 고쳤습니다. (3) 종류 목록에서 `note`를 뺐습니다. `note_id`는 앞 10 byte(80비트) 16자이므로 4.3절 규칙을 따릅니다. (4) 문자열은 정규화 없이 UTF-8이라고 적었습니다. 고정 벡터 두 개는 실행으로 맞았습니다.
- old_text:

> | template_id, field_id | hex 8자 | `^[0-9a-f]{8}$` | 첫 import 때 결정적으로 만들어 notetype JSON에 저장합니다(H9, R11). |

- new_text:

> [행 교체 290줄]
> | template_id, field_id | hex 8자 | `^[0-9a-f]{8}$` | 첫 import 때 아래 "파생 id의 입력"으로 만들어 notetype JSON에 저장합니다(H9, R11). |
>
> [행 교체 291줄]
> | notetype_id, deck_id, preset_id | base32 소문자 12자 | `^[a-z2-7]{12}$` | 새로 만들 때 `os.urandom(8)`의 앞 60비트. import 때는 아래 "파생 id의 입력"의 해시에서 앞 60비트 |
>
> [행 교체 294줄]
> | import device_id | `i-` + base32 12자 | `^i-[a-z2-7]{12}$` | `sha256("sunreeview/import/v1\0" + apkg 파일 sha256)`의 앞 60비트. sha256은 소문자 hex 64자의 ASCII 바이트입니다. |
>
> [삽입: 4.2절 303줄, 코드 블록 뒤의 줄 전체가 "규칙입니다."인 줄 바로 앞. 같은 줄이 여섯 개 있으므로 303줄로 고정합니다]
> 파생 id의 입력입니다.
>
> - 해시는 모두 sha256이고 입력은 바이트열입니다. 문자열은 정규화 없이 UTF-8로 씁니다.
> - 앞 60비트는 다이제스트 앞 8 byte를 소문자 base32로 쓴 문자열의 앞 12자입니다.
> - 이름공간 접두사는 `sunreeview/<종류>/v1\0`입니다. `\0`은 NUL 바이트 하나입니다.
> - 종류는 `notetype`, `deck`, `preset`, `field`, `template`, `import`입니다. note_id는 4.3절 규칙을 따릅니다.
> - notetype_id, deck_id, preset_id는 `sha256(접두사 + 원본 키)`에서 얻습니다. 원본 키는 importer가 정한 UTF-8 문자열입니다.
> - field_id와 template_id는 `sha256(접두사 + notetype_key + 꼬리)`의 앞 4 byte를 hex로 씁니다.
> - 추측입니다: notetype_key는 해당 notetype의 notetype_id 문자열입니다. 시험 벡터가 이 형식을 씁니다.
> - 원본에 config id가 있으면 꼬리는 `\0config\0<id>`입니다. id는 십진 ASCII입니다.
> - config id가 없으면 꼬리는 `\0ord\0<n>\0name\0<이름>`입니다. n은 0부터 세는 순서입니다.
> - 같은 notetype의 같은 종류(필드끼리, 템플릿끼리) 안에서 id가 겹치면 꼬리 뒤에 `\0salt\0<s>`를 붙입니다. s를 1부터 올려 처음 비는 id를 씁니다.
> - 필드와 템플릿은 각각 순서대로 처리하고 같은 종류에서 이미 배정한 id와만 겹침을 봅니다.
> - 한 번 만든 id는 notetype JSON에 저장합니다. 이름을 바꿔도 저장된 id를 씁니다.
> - 고정 벡터입니다. notetype_key `k7m2pq4xw3ra`의 첫 필드 `Front`(ord 0, config id 없음)는 `36f3da43`입니다.
> - 고정 벡터입니다. apkg sha256이 `sha256(b"x")`의 hex이면 import device id는 `i-wi5sjqlxzhbr`입니다.

- 코드 영향: `src/sunreeview/ids.py` 변경 없음(257-266, 274-283, 286-357줄이 위 규칙을 구현). `tests/spec/test_ids.py:321-355`가 이미 고정합니다. 미래 importer(S02)는 원본 키 문자열을 정하고 `notetype_key`에 notetype_id를 넘깁니다.
- 신뢰도: medium

#### CI-13 cloze 번호 상한 (소유자 결정)

- 문제: 계약 4.2는 cloze 번호를 1-999로 정하고(306줄) 상한을 확인하지 않았다고 적었습니다(308줄). 계획 v2(1534, 2251, 2560줄)는 1-500으로 맞추라고 합니다. 구현은 계약을 따라 999입니다(`ids.py:47-48, 43-44`, `common.schema.json:25, 54`). 시험이 c999 유효, c1000 무효를 고정합니다(`test_ids.py:220, 234`). Anki 소스는 `rslib/src/notetype/cardgen.rs:169`에서 `cloze_ord.saturating_sub(1).min(499)`입니다. 번호 500 이상은 모두 ord 499(c500) 카드가 됩니다.
- 판정: confirmed. owner_decision_needed. 동결 차단. 동결 뒤 상한을 줄이면 기존 기록을 거부할 수 있습니다.
- 검증: 사실은 모두 맞습니다. Anki 소스를 읽고 선택지 A의 정규식을 c0-c1099에서 실행해 1-500만 받는 것을 확인했습니다. 소유자 결정 항목이라 대신 고르지 않았습니다.
- 권고: 선택지 A(상한 500)를 추천합니다. 501-999의 card_key는 어떤 카드도 가리킬 수 없고 계획 v2가 같은 결정을 기록했습니다. 어느 쪽이든 importer가 501 이상을 `c500`으로 합치고 경고한다는 문장이 필요합니다. 번호 500 자체는 정상 번호이므로 경고하지 않습니다. 선택지는 8절에 있습니다. new_text는 선택지 A 기준입니다.
- old_text:

> - 일반 노트는 `-t` 뒤에 template_id를 씁니다. cloze는 `-c` 뒤에 번호 N(1-999)을 씁니다.
> - Anki의 cloze ord는 N-1입니다(R15).
> - 추측입니다: 상한 999는 Anki의 실제 상한과 맞는지 확인하지 않았습니다.

- new_text (선택지 A):

> - 일반 노트는 `-t` 뒤에 template_id를 씁니다. cloze는 `-c` 뒤에 번호 N(1-500)을 씁니다.
> - Anki의 cloze ord는 N-1입니다(R15).
> - Anki는 cloze ord를 499로 제한합니다(`rslib/src/notetype/cardgen.rs:169`). 번호 500 이상은 모두 ord 499(c500) 카드입니다.
> - importer는 501 이상의 cloze 번호를 `c500`으로 합치고 경고합니다.

정규식 코드 블록(299-300줄 두 줄)도 아래로 바꿉니다. 줄 번호보다 문구로 찾습니다.

```text
card_key  ^[a-z2-7]{16}-(t[0-9a-f]{8}|c([1-9][0-9]?|[1-4][0-9]{2}|500))$
bs 항목   ^(t[0-9a-f]{8}|c([1-9][0-9]?|[1-4][0-9]{2}|500))$
```

- 코드 영향: 선택지 A는 `ids.py:43-44, 47-48`, `ids.py:382-384`(`CLOZE_MAX` 검사와 오류 문구), `common.schema.json:25, 54`, `test_ids.py:220, 234, 256-258, 279`(`st.integers(1, 999)`)를 바꿉니다. `test_events.py:680`의 c1000은 A에서도 무효라 그대로입니다. c500 초과를 쓰는 다른 시험과 fixture는 없습니다. 선택지 B는 코드 변경이 없습니다.
- 신뢰도: high

#### CI-14 alias 해석 순서

- 문제: 4.4는 alias를 따라 card_key를 해석한다고만 하고 `cards`와 `notes`가 함께 있을 때의 순서, 깊이 세는 방법, 오류 시점을 정하지 않았습니다. 구현은 걸음마다 `cards`의 정확한 키를 먼저 보고 없으면 note_id 부분을 `notes`에서 찾습니다(`ids.py:529-554`). 카드 걸음과 노트 걸음을 합쳐 8걸음까지 허용하고 9걸음째와 되돌아온 키는 `AliasError`입니다. `aliases.json`을 읽을 때는 `cards`와 `notes`의 항목 키에서 시작하는 해석만 검사합니다(`ids.py:506-509`). 실행 출력입니다. cards {A-c2:A-c3}, notes {A:B}에서 A-c2는 B-c3입니다. notes {A:B}, cards {B-c2:B-c5}에서 A-c2는 B-c5입니다. 시험은 `test_ids.py:429-437, 454-471`입니다.
- 판정: revised. contract_edit_to_match_code. 동결 차단. 순서가 다르면 같은 입력에서 다른 card_key가 나옵니다.
- 검증 수정: 제안의 "읽을 때 모든 항목에서 검사"가 과장이었습니다. 항목 키가 아닌 card_key가 노트 alias를 거쳐 8걸음을 넘으면 읽을 때는 통과하고 해석할 때 `AliasError`입니다. 실행 확인입니다. notes {A:B}와 cards {B-c2:B-c3, ..., B-c9:B-c10}에서 `resolve_card(B-c2)`는 B-c10이고 `resolve_card(A-c2)`는 9걸음이라 오류입니다. 별도 불릿으로 나눴습니다.
- old_text:

> - 재구축이 alias를 따라 이벤트의 card_key를 해석합니다. 이벤트 파일은 고치지 않습니다.
> - 사슬 깊이는 8 이하입니다. 순환은 오류입니다.

- new_text:

> - 재구축이 alias를 따라 이벤트의 card_key를 해석합니다. 이벤트 파일은 고치지 않습니다.
> - 해석은 한 걸음씩 합니다. 걸음마다 `cards`에 같은 키가 있으면 그 값으로 바꿉니다.
> - `cards`에 없으면 note_id 부분을 `notes`에서 찾아 바꿉니다. `-t`와 `-c` 접미사는 그대로입니다.
> - 둘 다 없으면 멈춥니다. 같은 키에는 카드 항목이 노트 항목보다 먼저입니다.
> - 사슬 깊이는 걸음 수이고 8 이하입니다. 카드 걸음과 노트 걸음을 합쳐 셉니다.
> - 아홉 번째 걸음은 오류입니다. 이미 거친 키로 돌아오는 순환도 오류입니다.
> - 노트를 대상으로 하는 이벤트는 `notes`만 같은 걸음 규칙으로 따릅니다.
> - `bs` 항목의 형제 card_key도 같은 규칙으로 해석합니다.
> - `aliases.json`을 읽을 때 `cards`와 `notes`의 모든 항목 키에서 해석을 시험합니다. 오류가 있으면 파일 전체를 거부합니다.
> - 항목 키가 아닌 card_key가 노트 alias를 거쳐 8걸음을 넘으면 읽을 때는 통과하고 해석할 때 오류입니다.
> - 예시입니다. `notes`가 `A`에서 `B`로, `cards`가 `A-c2`에서 `A-c3`으로 가면 `A-c2`는 `B-c3`이 됩니다.

- 코드 영향: `ids.py` 변경 없음. `tests/spec/test_ids.py`에 cards와 notes가 같은 키에 겹치는 순서 시험(위 두 경우)을 더합니다. 항목이 아닌 키의 깊이 초과 시험도 더합니다. `fold.py:424-440, 488-496`이 같은 규칙을 씁니다.
- 신뢰도: high

#### CI-27 6.8절 예시 줄의 장치 id (CI-01에 병합)

- 문제: CI-01과 같은 결함입니다. 6.8 예시 줄의 `pe` 값(741, 746, 747줄)이 `d-k3q7x2m9a4tb`를 씁니다. 시험은 6으로 바꿔 씁니다(`test_fold.py:4, 58, 63-64`, `test_events.py:35, 40-41`).
- 판정: revised. editorial_only. 동결 차단 아님. 예시 문자열만 틀렸고 id 규칙과 코드는 맞습니다.
- 검증 수정: 제안의 old_text `"pe":"d-k3q7x2m9a4tb:3"`는 741줄 한 곳뿐이라 746줄(:4)과 747줄(:9)을 덮지 못합니다. 같은 문자열이 계약에 아홉 곳 있어 개별 편집은 누락하기 쉽습니다. CI-01을 replace_all로 먼저 적용하면 이 old_text가 사라져 적용이 실패합니다.
- 권고: 별도 편집 없이 CI-01에 병합합니다. 계약 전체에서 `d-k3q7x2m9a4tb`를 `d-k3q7x2m6a4tb`로 한 번에 바꿉니다. 대상은 124, 734(두 곳), 741, 746, 747, 1648, 1660, 1666줄 아홉 곳입니다. `"pe":"d-k3q7x2m9a4tb:3"` 한 줄 치환은 쓰지 않습니다.
- old_text:

> d-k3q7x2m9a4tb

- new_text:

> d-k3q7x2m6a4tb

- 코드 영향: 코드 변경 없음. `tests/spec/test_events.py:4-6`, `test_fold.py:4`의 "계약 예시가 틀려서 6을 쓴다" 주석은 계약 수정 뒤 지웁니다.
- 신뢰도: high

#### CI-49 media 이름 충돌 규칙

- 문제: 4.2 규칙 4는 충돌하면 `stem-<sha1 앞 8자>.ext`를 쓴다고만 합니다. 무엇을 해시하는지, 누구에게 붙이는지 정하지 않았습니다. 구현은 파일 내용 바이트의 sha1 hex 앞 8자를 씁니다(`src/sunreeview/store/contentrepo.py:350-357, 374`). 충돌하는 모든 파일에 접미사를 붙여 입력 순서에 영향받지 않게 하고(384-387) 이름과 내용이 같으면 한 파일로 봅니다(380). 이름이 120 byte를 넘거나 Windows 예약 이름이면 충돌이 없어도 접미사를 붙입니다(385-386). 정규화 전 원본 이름이 같고 내용이 다르면 오류입니다(375-376). 시험은 `test_contentrepo.py:633-657`입니다.
- 판정: revised. contract_edit_to_match_code. 동결 차단. 이름이 필드 참조 재작성과 결과 파일 이름을 정합니다. 내용 해시라는 점은 Anki와 같지만 Anki는 sha1 40자 전체를 씁니다.
- 검증 수정: (1) 오류 조건의 "같은 원본 이름"은 모호했습니다. `A.png`와 `a.png`가 다른 내용이면 오류가 아니라 접미사 충돌입니다. "정규화하기 전 원본 이름이 글자 그대로 같고"로 좁혔습니다. (2) 확장자가 매우 길면 stem을 줄여도 120 byte를 넘습니다. `a.`와 x 130개는 141 byte이고 `media_relpath`가 오류를 냅니다. "접미사를 붙이면 항상 자른다"는 문구가 거짓이라 오류 줄을 더했습니다. 실행 확인입니다.
- old_text:

> 4. `media/` 이름은 NFC로 정규화하고 소문자로 바꿉니다. 120 byte 이하입니다. 충돌하면 `stem-<sha1 앞 8자>.ext`를 씁니다(M9, C12).

- new_text:

> 4. `media/` 이름은 NFC로 정규화하고 소문자로 바꿉니다. 120 byte 이하입니다(M9, C12).
>    - 정규화한 이름이 같고 내용이 다른 파일이 둘 이상이면 모두 `stem-<sha1 앞 8자>.ext`로 바꿉니다.
>    - sha1은 파일 내용 바이트의 hex이고 앞 8자를 씁니다. 이름은 해시에 넣지 않습니다.
>    - 충돌한 파일 모두에 접미사를 붙입니다. 그래서 입력 순서가 결과를 바꾸지 않습니다.
>    - 정규화한 이름과 내용이 모두 같으면 한 파일입니다.
>    - 정규화하기 전 원본 이름이 글자 그대로 같고 내용이 다른 파일이 둘 들어오면 오류입니다.
>    - 정규화한 이름이 120 byte를 넘거나 Windows 예약 이름이면 충돌이 없어도 접미사를 붙입니다.
>    - 접미사를 붙인 이름이 120 byte를 넘으면 stem을 UTF-8 문자 경계에서 자릅니다. 끝의 `.`과 공백을 지웁니다.
>    - stem이 비면 `media`를 씁니다. 확장자는 마지막 `.` 뒤이고 앞부분이 비면 확장자가 없는 이름입니다.
>    - 확장자가 길어 stem을 줄여도 120 byte를 넘으면 오류입니다.
>    - 접미사를 붙인 이름이 다른 내용과 다시 겹치면 오류입니다.

- 코드 영향: `src/sunreeview/store/contentrepo.py` 변경 없음(343-394줄). `test_contentrepo.py:633-657`이 대부분 덮습니다. 긴 확장자 오류, `A.png`와 `a.png`의 접미사 충돌, 접미사 이름의 재충돌, 빈 stem 시험을 더합니다. 소문자화(`lower()`)와 충돌 검사(`casefold`)의 차이는 CI-52에 적었습니다.
- 신뢰도: high

#### CI-50 예약 이름의 범위

- 문제: 4.2 규칙 3은 `deck_slug`의 예약 이름만 막고 목록에 `com1`-`com9`, `lpt1`-`lpt9`만 넣었습니다. 구현은 `check_relpath`에서 모든 경로 구성 요소에 같은 검사를 하고(`src/sunreeview/store/contentrepo.py:138`) 확장자가 있어도(`con.txt`) 막습니다. 비교 전에 NFKC, casefold, 끝 공백 제거를 하고 첫 `.` 앞만 봅니다(81-89). 목록에 `com0`, `lpt0`도 넣었습니다(`ids.py:50-54`). 그래서 deck_slug `com0`과 `lpt0`이 계약상 허용인데 코드는 거부합니다. 제어 문자, `\ : * ? " < > |`, 끝의 점과 공백, NFC 아님, 255 byte 초과, `.git`도 막지만(107-142) 계약에 없습니다. 시험은 `test_contentrepo.py:92-97, 528-541`입니다.
- 판정: revised. contract_edit_to_match_code. 동결 차단. 동결 뒤 범위를 넓히거나 좁히면 기존 저장소가 깨질 수 있습니다.
- 권고: 더 엄격한 쪽이 안전하므로 계약을 코드에 맞춥니다.
- 검증 수정: (1) "저장소의 모든 경로에 적용"은 과장이었습니다. 학습자 변경 집합 검사(V01-V03)는 정규식만 쓰고 예약 이름 검사를 하지 않습니다. 검사는 `deck_slug_checked`, `check_relpath`, `check_tree`에서 합니다. (2) media 이름은 거부가 아니라 접미사를 붙입니다(CI-49). 접미사를 붙인 최종 이름이 검사를 통과해야 한다고 적어 두 항목을 맞췄습니다. (3) `check_tree`는 최상위 `.git` 폴더를 건너뜁니다. (4) `.git` 비교는 보이지 않는 서식 문자를 빼고 NFKC와 casefold로 합니다. (5) `com0`과 `lpt0`이 일부 Windows에서 예약이 아니라는 말은 소스로 확인하지 못해 추측으로 표시했습니다.
- old_text:

> 3. deck_slug에 Windows 예약 이름(`con`, `prn`, `aux`, `nul`, `com1`-`com9`, `lpt1`-`lpt9`)을 쓰지 않습니다.

- new_text:

> 3. 덱 저장소의 모든 경로 구성 요소에 Windows 예약 이름(`con`, `prn`, `aux`, `nul`, `com0`-`com9`, `lpt0`-`lpt9`)을 쓰지 않습니다.
>    - 확장자가 있어도 거부합니다. `con.txt`가 그 예입니다.
>    - 비교는 첫 `.` 앞부분만 봅니다. NFKC로 바꾸고 끝의 공백을 지운 뒤 casefold합니다.
>    - 추측입니다: `com0`과 `lpt0`은 Windows 버전에 따라 예약이 아닐 수 있습니다. 확인하지 않았고 미리 막습니다.
>    - 이 검사는 deck_slug와 덱 저장소의 모든 경로에 적용됩니다. `check_tree`도 같은 검사를 합니다.
>    - `media/` 이름이 예약 이름이면 접미사를 붙입니다(규칙 4). 접미사를 붙인 최종 이름이 이 검사를 통과해야 합니다.
>    - 학습자 변경 집합은 V01의 정규식이 막으므로 이 검사를 따로 하지 않습니다.
>    - 다음도 거부합니다. 제어 문자, `\ : * ? " < > |`, `.`이나 공백으로 끝나는 이름입니다.
>    - 또한 NFC가 아닌 경로, 255 byte를 넘는 구성 요소를 거부합니다.
>    - `.git`과 `git~1`도 거부합니다. 보이지 않는 서식 문자를 빼고 NFKC와 casefold로 비교합니다.
>    - `check_tree`는 저장소 최상위의 `.git` 폴더 자체는 건너뜁니다.

- 코드 영향: `ids.py:50-54`, `src/sunreeview/store/contentrepo.py:81-142` 변경 없음. `test_contentrepo.py:92`의 slug 목록에 `com0`, `lpt0`을 더하고 `con.txt` 구성 요소 거부 시험과 보이지 않는 문자를 낀 `.git` 거부 시험을 더합니다.
- 신뢰도: high

#### CI-51 소문자 ASCII 범위

- 문제: 4.2 규칙 1은 경로의 모든 구성 요소가 소문자 ASCII라고 하지만 규칙 4의 media 이름은 NFC 소문자이고 비 ASCII를 허용합니다. 4.1절 목록 밖의 루트 파일(`LICENSE`, `README.md`)도 있을 수 있습니다. 구현은 정규식으로 정하는 경로에만 소문자 ASCII를 강제하고 `media/`는 NFC 소문자로만 검사합니다(`src/sunreeview/store/contentrepo.py:857-899`).
- 판정: revised. contract_edit_to_match_code. 동결 차단 아님. id, 해시, 정렬은 바뀌지 않습니다.
- 권고: 규칙 1의 범위를 정규식으로 정하는 경로로 좁히고 media와 루트 파일 예외를 씁니다. 루트 파일에 소문자를 강제할지는 소유자가 바꿀 수 있지만 현재 코드와 계획에 그 요구는 없습니다.
- 검증 수정: (1) "id로 만드는 경로"는 `decks/<deck-slug>/`를 빼는 것처럼 읽혀서 "정규식으로 정하는 경로"로 고쳤습니다. 덱 폴더도 `DECK_SLUG_RE`로 소문자 ASCII입니다. (2) 루트 파일 예외는 덱 저장소에만 해당합니다. 기록 저장소는 V01이 학습자 폴더 밖 경로를 거부합니다. (3) "대소문자만 다른 이름은 어느 경우에도 거부"는 과장이었습니다. `find_case_collisions`는 파일만 비교하므로 `['A/x','a/y']`는 잡지 못합니다. "대소문자만 다른 파일 경로"로 좁혔습니다.
- old_text:

> 1. 경로의 모든 구성 요소는 소문자 ASCII입니다. 정규식이 이를 보장합니다.

- new_text:

> 1. 정규식으로 정하는 경로의 모든 구성 요소는 소문자 ASCII입니다. `decks/<deck-slug>/`, `notetypes/<id>/`, `presets/<id>.json`, `learners/<id>/`가 그 경로입니다.
>    - `media/` 이름은 예외입니다. NFC 소문자이고 비 ASCII 문자를 허용합니다(규칙 4).
>    - 덱 저장소에서 4.1절 목록에 없는 루트 파일(`LICENSE`, `README.md`)은 소문자를 강제하지 않습니다.
>    - 기록 저장소는 학습자 폴더 밖의 경로를 V01이 거부합니다.
>    - 대소문자만 다른 파일 경로는 규칙 2가 거부합니다.

- 코드 영향: 코드 변경 없음. `test_contentrepo.py`에 `LICENSE`, `README.md`가 `check_tree`를 통과하는 시험을 더합니다.
- 신뢰도: high

#### CI-52 대소문자 중복 검사 범위

- 문제: V01과 4.2 규칙 2는 소문자화 뒤 중복 검사를 요구하지만 정규식 두 개가 이미 소문자만 허용합니다. V01을 통과한 경로에는 대소문자 중복이 생길 수 없습니다. 구현은 `check_learner_changes`에서 변경 집합 전체에 casefold와 NFC 폴딩으로 방어 검사를 합니다(`src/sunreeview/store/contentrepo.py:145-181, 215-223`). 파일과 같은 이름의 폴더도 충돌로 봅니다(166-173). 기준 트리와는 비교하지 않습니다. 덱 저장소 `check_tree`가 작업 트리 전체에 같은 검사를 합니다(857-899). 시험은 `test_contentrepo.py:503-526`입니다.
- 판정: revised. editorial_only. 동결 차단 아님. 정규식 경로에서는 도달할 수 없는 방어 검사이고 동작과 형식은 바뀌지 않습니다. 아래 media 이름 불일치는 코드 확인이 필요합니다.
- 권고: 검사가 방어용이고 범위가 변경 집합임을 씁니다. 11.2절 V01의 "소문자화 중복" 문구와 8.4절 verify 표 L0 행의 "대소문자 중복"도 같은 뜻으로 맞춥니다(다른 묶음).
- 검증 수정: (1) 비교 방식은 NFC, casefold, NFC 세 단계입니다(`_fold`). (2) 폴더끼리만 대소문자가 다르면 그 안의 파일 경로가 겹칠 때만 잡습니다. 한 줄을 더했습니다. (3) 새로 찾은 불일치입니다. `plan_media_names`는 `str.lower()`로 소문자화하고 `find_case_collisions`는 casefold를 씁니다. `ß.png`와 `ss.png`는 접미사 없이 그대로 두지만 충돌 검사는 둘을 충돌로 봅니다. importer가 만든 저장소를 `check_tree`가 거부할 수 있습니다. 이는 CI-49 묶음이 코드(`plan_media_names`가 `_fold` 기준으로 충돌을 묶기)나 문구로 닫을 몫입니다. 그 결정 전에는 "코드 확인 필요"로 표시합니다.
- old_text:

> 2. 검증기는 그래도 소문자화 뒤 중복을 검사합니다(M9).

- new_text:

> 2. 정규식이 소문자만 허용하므로 V01을 통과한 경로에는 대소문자 중복이 생길 수 없습니다. 검증기는 방어용으로 한 번 더 검사합니다(M9).
>    - 검사 범위는 한 제출의 변경 집합 전체입니다. 기준 트리와는 비교하지 않습니다.
>    - 비교 문자열은 NFC, casefold, NFC 순서로 만듭니다. NFC와 NFD 표기는 같은 이름입니다.
>    - 파일과 같은 이름(대소문자 무시)의 폴더도 충돌입니다.
>    - 폴더끼리만 대소문자가 다르면 그 안의 파일 경로가 겹칠 때만 잡습니다.
>    - 덱 저장소 점검(`check_tree`)은 작업 트리의 모든 파일에 같은 검사를 합니다.

- 코드 영향: 코드 변경 없음. 단 위 (3)의 `ß`와 `ss` 불일치는 CI-49 묶음에서 코드나 문구로 닫습니다.
- 신뢰도: high

#### CI-53 노트 파일의 tags와 본문 모양

- 문제: 4.3 노트 파일 규칙은 키 정렬과 한 줄 필드 값만 정합니다. tags의 순서, 중복, 허용 문자와 파일 본문의 모양은 정하지 않았습니다. 구현은 tags를 중복 없이 코드 포인트 순서(대소문자 구분)로 정렬하고(`src/sunreeview/store/contentrepo.py:496, 566`) 한 줄 배열로 씁니다(499-518). 빈 태그와 공백이 든 태그는 거부합니다(552-559). 본문은 2칸 들여쓰기, 필드마다 한 줄, 비 ASCII 그대로입니다. 읽을 때는 정렬되지 않은 tags도 받습니다. 시험은 `test_contentrepo.py:250-310`입니다. 추측입니다: Anki 태그는 대소문자를 구분하지 않으므로 구분하는 쪽이 Anki와 다릅니다.
- 판정: revised. contract_edit_to_match_code. 동결 차단. 파일 형식과 정렬의 정본이고 golden 바이트와 교사 사이 git diff 안정성(M6)을 정합니다.
- 권고: 대소문자 처리가 Anki와 다름을 18절 미검증에 한 줄 더하길 권합니다. 예시 JSON을 저장 순서로 바꾸면 둘째 불릿이 필요 없습니다.
- 검증 수정: (1) 새 문구의 "최상위 키 정렬"이 4.3 예시(361-370줄)의 키 순서(`format_version`, `note_id`, ...)와 모순이었습니다. 실제 저장 순서는 `anki_guid`, `fields`, `format_version`, `note_id`, `notetype`, `pos`, `tags`입니다. 예시가 저장 형식이 아니라고 적었습니다. (2) 구분자가 빠졌습니다. 코드는 `json.dumps` 기본값이라 배열은 쉼표 뒤 공백 하나입니다. (3) 문자열 이스케이프를 정했습니다. U+007F와 U+2028은 이스케이프하지 않고 U+0000-U+001F, 따옴표, 역슬래시만 합니다. (4) "공백 문자"는 파이썬 `\s`(유니코드 공백 전체)입니다. (5) 동결 차단 근거를 T04에서 바꿨습니다. T04는 한 구현 안에서는 정렬이 바뀌어도 통과합니다.
- old_text:

> - 키는 정렬합니다. 필드 값은 한 줄 문자열입니다. 줄바꿈은 `\n`으로 이스케이프합니다(X21).

- new_text:

> - 키는 정렬합니다. 정렬은 Unicode 코드 포인트 순서입니다. 최상위 키와 `fields`의 field_id에 적용합니다.
> - 저장 순서는 `anki_guid`, `fields`, `format_version`, `note_id`, `notetype`, `pos`, `tags`입니다. 위 예시는 읽기 쉬운 순서이고 저장 형식이 아닙니다.
> - 필드 값은 한 줄 문자열입니다. 줄바꿈은 `\n`으로 이스케이프합니다(X21).
> - `tags`는 중복을 없애고 코드 포인트 순서로 정렬합니다. 대소문자를 구분합니다.
> - `tags`는 한 줄 배열로 씁니다. 요소 사이는 `, `입니다. 빈 배열은 `[]`입니다.
> - 빈 태그와 유니코드 공백 문자(정규식 `\s`)가 든 태그는 거부합니다.
> - 본문은 들여쓰기 2칸, LF, 끝의 줄바꿈 하나입니다. `fields`는 항목마다 한 줄입니다.
> - 문자열은 JSON 규칙으로 씁니다. 비 ASCII 문자는 이스케이프하지 않습니다. 따옴표, 역슬래시, U+0000-U+001F만 이스케이프합니다.
> - 읽을 때는 정렬되지 않은 `tags`도 받아들입니다. 다시 쓸 때 정렬하고 중복을 합칩니다.

- 코드 영향: `src/sunreeview/store/contentrepo.py` 변경 없음(472-571줄). `test_contentrepo.py`에 중복 태그, 정렬되지 않은 태그, 대소문자 정렬(B가 a보다 앞), U+007F 원문 출력 시험을 더합니다.
- 신뢰도: high

### 5.2 G02 이벤트 줄 형식과 파서 엄격도 (6.1-6.2)

#### CI-02 줄 크기 한도와 거부 코드

- 문제: 6.1 규칙 2는 줄 4,096 byte 이하라고만 씁니다. LF를 세는지 말하지 않습니다. 넘을 때 V04는 `E_SCHEMA`, V10과 11.3은 `E_SIZE`입니다. 코드는 LF를 포함해 세고(`events.py:762`, `verify.py:211`, `events.py:964`) 초과를 모두 `E_SIZE`로 다른 검사보다 먼저 거부합니다. 시험은 `test_events.py`의 `test_line_size_limit_counts_the_lf`, `test_eventlog.py:177`입니다.
- 판정: revised. contract_edit_to_match_code. 동결 차단.
- 검증 수정: 4,096을 고정값으로 쓰면 11.3과 어긋납니다. 한도는 `course.json`의 `limits.line_bytes`로 바뀝니다(`events.py:87, 761, 964`, `verify.py:211`). "다른 검사보다 먼저"는 "줄 검사 중 가장 먼저"로 좁힙니다. 경로 같은 파일 수준 검사는 줄 검사보다 앞입니다. 실행 확인: 본문 4,095 byte는 크기 검사를 지나 JSON 오류가 나고, 본문 4,096 byte는 `E_SIZE`입니다. CI-24와 한 쌍으로 적용합니다.
- 권고: 6.9 표와 11.3 표의 줄 한도 칸에 "(LF 포함)"을 덧붙입니다. 11.3 쪽은 필수입니다.
- old_text:

> 2. 한 줄이 JSON 객체 하나입니다. 줄은 4,096 byte 이하입니다.

- new_text:

> 2. 한 줄이 JSON 객체 하나입니다. 줄은 끝의 LF를 포함해 4,096 byte 이하입니다. 기본값이고 `limits.line_bytes`로 바뀝니다(11.3절).
>    - 기본값에서 본문은 4,095 byte 이하입니다. LF가 없는 입력도 LF를 더해 셉니다.
>    - 한도를 넘으면 줄 검사 중 가장 먼저 `E_SIZE`로 거부합니다. `E_SCHEMA`가 아닙니다.
>    - 쓰는 쪽도 같은 한도를 지킵니다. 넘는 줄은 쓰지 않습니다.

- 코드 영향: 없음.
- 신뢰도: high

#### CI-03 ovr 표의 키 순서

- 문제: 6.1 규칙 3은 키 순서가 표의 순서라고 합니다. 6.5 ovr 표는 `after`가 `pe`보다 앞입니다. 6.8 예시와 6.3 rev 표는 `pe`가 `after`보다 앞입니다. 코드는 예시를 따릅니다(`events.py:185-186`). 시험 `test_example_lines_round_trip_byte_for_byte`가 이 순서를 고정합니다. 읽는 쪽은 순서에 의존하지 않으므로 쓰는 바이트만 걸립니다.
- 판정: confirmed. contract_edit_to_match_code. 동결 차단. 다른 구현이 표 순서로 쓰면 golden이 깨집니다.
- 검증 수정: 6.1 규칙 3에 중첩 객체 순서 한 줄이 별도 편집으로 필요합니다. 이 묶음의 어느 new_text에도 없었습니다. 아래 "추가 편집"으로 둡니다.
- old_text:

> | `after` | object | `sched`일 때 예 | 6.4절의 전체 상태 |
> | `pe` | str 또는 null | 아니오 | `rev.pe`와 같습니다. `sched`일 때만 씁니다. |

- new_text:

> | `pe` | str 또는 null | 아니오 | `rev.pe`와 같습니다. `sched`일 때만 씁니다. |
> | `after` | object | `sched`일 때 예 | 6.4절의 전체 상태 |

- 추가 편집 (6.1 규칙 3 끝에 덧붙임):

> 중첩 객체도 표의 순서입니다. `val`은 tag가 `n`, `on`, sched가 `why`, `rc`, extend가 `new`, `rev`입니다. `after`는 6.4절 표 순서입니다.

- 코드 영향: 없음. 코드는 `events.py` `_val_dict`, `_after_dict`에서 이미 이 순서로 씁니다.
- 신뢰도: high

#### CI-04 엄격 파서와 관대 파서

- 문제: 6.1 규칙 9와 V05는 알 수 없는 키를 거부합니다. 14.2는 옛 앱이 모르는 필드를 무시한다고 합니다. 계약에 두 파서의 구분이 없습니다. 코드는 `parse_line(strict=True 기본)`과 `strict=False`로 나눕니다(`events.py:681-705, 742-785`). 8.3 규칙 7은 알 수 없는 `k`를 건너뛰지만 14.2는 새 `k`에 `v`를 올리라고 합니다. 코드도 갈립니다. `parse_line(strict=False)`는 알 수 없는 `k`를 `E_SCHEMA`로 거부하고, `store/lines.py`의 `parse_stored_line`은 `UnknownEvent`로 건너뜁니다. `eventlog.py`의 `read_events_since(strict=False)`는 거부합니다.
- 판정: revised. contract_edit_to_match_code. 동결 차단. 신뢰도 medium.
- 검증 수정: 관대 파서의 정지 기준은 `course.json`의 `v_max`가 아니라 "앱이 아는 가장 큰 `v`"입니다(`events.py:47-48, 486-487`). 알 수 없는 `k`는 ASCII 영숫자 1-16자일 때만 건너뜁니다(`store/lines.py:49`). 시험은 `test_cache_rebuild.py:693`이 `parse_stored_line` 경로를 이미 확인합니다. 없는 것은 `eventlog` 읽기 경로 시험입니다. 추측입니다: 소유자가 14.2 쪽(거부)을 택해도 같은 `v`의 알 수 없는 `k`는 정상 데이터에서 나오지 않아 호환 문제는 없습니다.
- old_text:

> 9. 알 수 없는 키가 있으면 검증기가 거부합니다. 이 규칙이 자유 텍스트 비수집을 구조로 강제합니다(결정 2.2).

- new_text:

> 9. 파서는 엄격 파서와 관대 파서 두 가지입니다.
>    - 엄격 파서는 검증기와 서버가 씁니다. 알 수 없는 키가 있으면 `E_SCHEMA`로 거부합니다. 이 규칙이 자유 텍스트 비수집을 구조로 강제합니다(결정 2.2).
>    - 관대 파서는 앱이 저장된 줄을 읽을 때 씁니다(14.2절). 아는 `v`의 줄에서 알 수 없는 키를 버립니다.
>    - 관대 파서는 알 수 없는 `ovr` op, `cfg` 키, `k`의 줄을 건너뛰고 개수를 셉니다(8.3절 7항). `k`는 ASCII 영숫자 1-16자일 때만 건너뜁니다.
>    - 관대 파서도 `v`가 앱이 아는 가장 큰 `v`보다 크면 `E_FORMAT`으로 멈춥니다.
>    - 관대 파서도 필수 키, 열거값, 형식, 크기, 깊이, 중복 키 규칙을 지킵니다. 건너뛴 줄도 `v`, `seq`, `ts`는 검증합니다.

- 코드 영향: `store/eventlog.py`의 `_read_part`와 `read_events_since(strict=False)`가 `parse_stored_line`과 같은 읽기를 쓰게 맞춥니다. `events.py` `parse_line(strict=False)` docstring에 알 수 없는 `k` 처리를 적습니다. `tests/spec`에 `eventlog` 경로의 건너뛰기와 `v`가 큰 줄의 `E_FORMAT` 시험을 더합니다. `test_events.py:1219-1222`의 "새 k는 거부" 주석을 새 문구에 맞춥니다.
- 신뢰도: medium

#### CI-05 중첩 깊이 정의

- 문제: 6.1 규칙 7은 깊이 4 초과를 거부한다고 하지만 세는 방법이 없습니다. 코드는 최상위 객체를 깊이 1로 세고 객체와 배열을 셉니다. 스칼라는 세지 않습니다. 4를 넘으면 `E_SCHEMA`입니다(`events.py:53-54, 721-737, 783-784`). 관대 모드에서 버려질 키도 셉니다. 현재 유효한 줄의 최대 깊이는 2입니다.
- 판정: confirmed. contract_edit_to_match_code. 동결 차단 아님. 유효한 줄이 깊이 2를 넘지 않고 엄격 파서는 알 수 없는 키를 이미 거부합니다.
- old_text:

> 7. NaN, Infinity, 중복 키, 깊이 4 초과 중첩은 거부합니다.

- new_text:

> 7. NaN, Infinity, 중복 키, 깊이 4 초과 중첩은 `E_SCHEMA`로 거부합니다.
>    - 깊이는 최상위 객체를 1로 셉니다. 객체와 배열이 깊이를 1씩 늘립니다. 스칼라는 늘리지 않습니다.
>    - 지금의 유효한 줄은 깊이 2를 넘지 않습니다.
>    - 관대 파서도 버릴 키를 포함해 같은 한도를 지킵니다.

- 코드 영향: 없음.
- 신뢰도: high

#### CI-06 소수 반올림과 수의 범위

- 문제: 6.1 규칙 8은 쓸 때 6자리 반올림만 말합니다. 코드는 읽을 때도 반올림합니다(`events.py:364`). 부동소수 칸의 정수는 float로 바꾸고, 쓸 때는 지수 없이 쓰며 `-0.0`은 `0.0`입니다(836-853). 정수 칸의 `1.0`은 거부하고 정수는 ±(2^53-1) 안입니다. 시험은 `test_floats_are_rounded_to_six_decimals_and_serialized_without_exponent` 등입니다. 반올림은 `round(x, 6)`이고 동률은 짝수 쪽입니다.
- 판정: revised. contract_edit_to_match_code. 동결 차단. 읽을 때의 반올림이 접기 입력과 정규형을 정합니다.
- 검증 수정: 1e9 한도는 반올림 전 입력에 적용합니다(`events.py:359-360`이 363의 `round`보다 앞). 실행 확인: 1000000000.0000004는 `E_SCHEMA`입니다. 필드 범위(`dr` 0.70-0.99 등)는 반올림 뒤입니다. 정수 칸에는 `4e0`도 거부합니다. 지수 표기 입력(`1e-7`)은 float 칸에서 받는다고 적습니다.
- 대안: 7자리 이상 입력을 `E_SCHEMA`로 거부하는 안은 채택하지 않습니다. 비규격 도구의 줄을 막고 코드와 시험을 바꿔야 합니다.
- old_text:

> 8. 부동소수는 소수점 아래 6자리로 반올림해서 씁니다.

- new_text:

> 8. 부동소수는 소수점 아래 6자리로 반올림하고 지수 없이 씁니다. 읽는 쪽도 같은 반올림을 합니다.
>    - 6자리를 넘는 입력은 오류가 아닙니다. 반올림한 값이 줄의 값입니다. 지수 표기 입력(`1e-7`)도 float 칸에서는 받습니다.
>    - 반올림은 double의 정확한 값 기준이고 동률이면 짝수 쪽입니다. Python `round(x, 6)`과 같습니다.
>    - 필드의 값 범위(예: 0.70-0.99)는 반올림 뒤에 검사합니다.
>    - float은 반올림 전 입력의 절댓값이 1e9 이하여야 합니다. 넘으면 `E_SCHEMA`입니다.
>    - `-0.0`은 `0.0`으로 씁니다. `1e-06`이 아니라 `0.000001`로 씁니다.
>    - float 칸에 정수가 오면 읽을 때 float로 바꿉니다. 쓸 때는 `2.0`처럼 소수점을 붙입니다.
>    - 정수 칸에 float 형태(`4.0`, `4e0`)가 오면 `E_SCHEMA`입니다. 정수는 ±(2^53 - 1) 안이어야 합니다.

- 코드 영향: 없음. 소유자가 대안을 택하면 `events._float`에서 반올림 전후 값을 비교해 거부하게 바꿉니다.
- 신뢰도: high

#### CI-07 null과 생략의 구분

- 문제: 6.3 각주는 import 장치에서 (*) 필드를 null 또는 생략으로 허용한다고만 합니다. 코드는 둘을 다른 바이트로 봅니다. 파서가 명시적 null 키를 `nulls` 집합에 기억하고(`events.py:218, 427-437`) `canonical_key`가 구별하며 다시 쓸 때 null을 보존합니다(876-880). 접기는 둘을 같은 값(없음)으로 봅니다. 시험은 `test_T14_an_import_line_with_a_star_field_absent_differs_from_the_same_field_null` 등입니다.
- 판정: revised. contract_edit_to_match_code. 동결 차단. 정규형이 같은 id의 두 줄이 중복인지 오류인지를 가릅니다.
- 검증 수정: "타입에 null이 있는 키만 null을 쓸 수 있다"는 import 장치에서 거짓입니다. import 장치는 `fq`, `did`, `day`, `off`에도 null을 쓸 수 있습니다(6.3 각주가 허용). 일반 장치로 한정하고 import 예외를 따로 씁니다. 일반 장치의 `fq`, `did`, `day`, `off`는 null도 생략도 거부합니다. "선택 키는 값이 없으면 생략해도 된다"는 writer 규칙이라 근거가 부족하여 뺐습니다. 추측입니다: 앱 writer가 아직 없어 근거는 예시 한 줄뿐입니다.
- 대안: 정규형에서 둘을 같게 보는 안은 중복 검출을 느슨하게 하므로 채택하지 않습니다.
- old_text:

> (*) import 장치(`i-`)의 줄에서는 선택입니다. null 또는 생략을 허용합니다.

- new_text:

> (*) import 장치(`i-`)의 줄에서는 선택입니다. null 또는 생략을 허용합니다.
>
> null과 생략은 다른 바이트입니다.
>
> - 읽는 쪽은 둘을 같은 값(없음)으로 접습니다.
> - 중복 비교의 정규형은 둘을 구별합니다. 같은 id의 두 줄이 이 점만 달라도 오류입니다(6.2절).
> - 일반 장치에서 null을 쓸 수 있는 키는 타입에 null이 있는 키뿐입니다. `bs`와 `lk`는 null을 거부합니다.
> - 일반 장치에서 `fq`, `did`, `day`, `off`는 null도 생략도 거부합니다. `cv`와 `after`는 키가 필수이고 null을 허용합니다.
> - import 장치는 (*) 필드에 null을 쓸 수 있습니다. 6.8절 예시의 `"pe":null`은 알던 sched 쓰기가 없다는 뜻입니다.
> - 쓰는 쪽이 `pe`를 null로 쓸지 생략할지는 미검증입니다. writer 설계에서 정합니다.

- 코드 영향: 없음. 소유자가 대안을 택하면 `canonical_key`에서 `nulls`를 무시하고 T14 시험 두 개를 고칩니다.
- 신뢰도: medium

#### CI-24 V04의 CR 코드와 크기 조건

- 문제: 구현자는 6.1 규칙 1과 V04에 CR의 코드가 없다고 보고했습니다. 실제로는 V04 행이 CR을 `E_SCHEMA`로 정합니다. 코드도 같습니다(`events.py:765-766`, `verify.py:214-215`). 실제 문제는 V04가 줄 크기도 `E_SCHEMA`로 묶어 V10(`E_SIZE`)과 충돌하는 점입니다(CI-02).
- 판정: revised. contract_edit_to_match_code. 동결 차단. 제안은 editorial_only와 비차단이었으나 검증이 고쳤습니다.
- 검증 수정: V04에서 줄 크기를 빼면 큰 줄의 거부 코드가 `E_SCHEMA`에서 `E_SIZE`로 바뀝니다. CI-02가 동결 항목이므로 이 행도 같은 단위입니다. 8.4 L0 행(1114줄)은 이미 줄 크기에 `E_SIZE`를 씁니다.
- old_text:

> | V04 | UTF-8, BOM 없음, CR 없음, LF로 끝남, 줄 4,096 byte 이하 | `E_SCHEMA` | 6.1절 |

- new_text:

> | V04 | UTF-8, BOM 없음, CR 없음(CRLF와 홀로 있는 CR 모두), LF로 끝남. 줄 크기는 V10이 봅니다. | `E_SCHEMA` | 6.1절 |

- 코드 영향: 없음. 시험 `test_crlf.py:71, 79`, `test_verify.py:183`이 이미 확인합니다.
- 신뢰도: high

### 5.3 G03 rev, after, ovr 필드와 값 범위 (6.3-6.5)

#### CI-08 (*) 필드의 읽기 규칙

- 문제: 6.3 표의 (*) 필드는 import 장치에서만 선택인데 계약은 한 줄뿐입니다. 장치 id가 줄에 없고 경로에서 온다는 점, 장치 id를 모를 때의 읽기, 일반 장치의 null 범위가 빠졌습니다. 코드는 `event_from_dict`(device_id가 `i-`로 시작할 때만 import), `_parse_rev`의 `star()`, `REV_REQUIRED_NON_IMPORT`로 정합니다. 시험은 `test_events.py:411-428, 757-790`입니다.
- 판정: revised. contract_edit_to_match_code. 동결 차단.
- 검증 수정: 원안 9번 규칙("표시 없는 필드는 모두 필수")은 틀립니다. `odid`, `rr`, `bs`, `lk`, `pe`는 필수 열이 "아니오"입니다. 실행 확인: 일반 장치에서 이들이 없는 줄이 통과합니다. 7번은 "다시 직렬화할 때"로 한정했습니다(6.1 규칙 5와 혼동 방지). 2번은 장치 id를 모르면 일반 장치로 읽는다는 한 줄로 줄였습니다.
- old_text:

> (*) import 장치(`i-`)의 줄에서는 선택입니다. null 또는 생략을 허용합니다.

- new_text:

> (*) 표시 필드는 import 장치(`i-`)의 줄에서만 선택입니다. 이 장치에서는 null 또는 생략을 허용합니다.
>
> (*) 필드의 읽기 규칙입니다.
>
> 1. 장치 id는 줄에 없습니다. 검증기는 파일 경로의 장치 id로 import 장치인지 정합니다.
> 2. 장치 id를 알 수 없으면 일반 장치로 읽습니다. (*) 필드를 모두 요구합니다.
> 3. 일반 장치(`d-`)에서는 (*) 키가 모두 있어야 합니다.
> 4. 일반 장치에서 `fq`, `did`, `day`, `off`는 null을 거부합니다.
> 5. 일반 장치에서 `cv`와 `after`는 null을 허용합니다. 키는 반드시 있어야 합니다.
> 6. import 장치에서 키의 생략과 null은 정규형이 다릅니다. 같은 키에 둘이 있으면 내용이 다른 오류입니다(6.2절).
> 7. 다시 직렬화할 때 생략은 생략으로, null은 null로 씁니다.
> 8. import 장치도 (*) 필드가 있으면 같은 타입과 범위 규칙을 따릅니다.
> 9. 필수 열이 `예`이고 (*)가 없는 필드는 모든 장치에서 필수입니다. 필수 열이 `아니오`인 필드는 모든 장치에서 선택입니다.
> 10. `after`가 있으면 그 안의 필수 필드도 같은 규칙으로 요구합니다.
> 11. 위반은 `E_SCHEMA`입니다.

- 코드 영향: 없음.
- 신뢰도: high

#### CI-09 값 범위 6.4.1절 신설

- 문제: 6.3-6.5 표는 값의 범위를 열어 둡니다. 정수 한계가 없습니다. `rev.ivl`, `lastivl`, `after.ivl`, `left`, `fac`, `dr`, `dec`, `s`, `d`, `lrt`, `pos`, `odue`, `extend` 값의 범위도 없습니다. `due`와 `qu`의 관계와 `ts` 하한이 걸리는 위치도 없습니다. 6.4 규칙 3은 이 문서가 필드 이름과 타입만 고정한다고 해서 범위 고정과 어긋납니다. 코드는 `events.py`의 `_int`, `_float`, `_parse_after`, `_parse_rev`, `_parse_ovr_val`, `_parse_common`, `check_ts_bounds`로 정합니다. 추측입니다: `dec`, `s`, `d`의 무범위는 의도가 아니라 oracle(O03, O09) 확인 전의 보류일 수 있습니다.
- 판정: revised. contract_edit_to_match_code. 동결 차단. 신뢰도 medium.
- 검증 수정: (1) 규칙 4가 부정확합니다. 1e9 검사는 반올림 전, 범위(`dr` 0-1 등)는 반올림 뒤입니다. 실행 확인: `after.s=1000000000.0000004`는 `E_SCHEMA`이고 `dr=1.0000004`는 통과합니다. (2) float 칸이 JSON 정수 표기를 받는 점을 규칙에 넣었습니다. (3) `check_ts_bounds` 호출은 `verify.py`와 `eventlog.py`뿐이라는 근거는 틀렸습니다. `events.py:1045`의 `validate_device_stream`도 호출하고 `read_device_log`와 `recover_state`가 이를 부릅니다. 접기와 재구축만 하한을 다시 검사하지 않습니다. (4) `ts<1`은 `E_SCHEMA`(V05), 하한 미만은 `E_TS`임을 6.2절 표의 "하한 E_TS"와 겹치지 않게 한 줄 더했습니다. (5) `left`와 `fac`에 O03 미검증 표시를 달고 `dec`, `s`, `d`는 O09로 남깁니다. (6) `undo.tgt`와 `seq` 행은 6.6 담당으로 넘깁니다.
- 6.4.1 번호는 계약 문서에서 처음 쓰는 3단계 번호입니다. 부록의 절 참조 목록을 맞춥니다. 추측입니다: 영향이 작습니다.
- old_text:

> 3. `left`, `fac` 같은 숫자의 의미는 oracle로 확인합니다. 이 문서는 필드 이름과 타입만 고정합니다(13절의 O03).
> 4. 신규 카드의 초기 상태는 type 0, queue 0, `due`는 노트의 `pos`입니다. 교사가 `pos`를 바꾸면 이벤트가 없는 카드의 순서가 바뀝니다(V1 규칙 17).

- new_text:

> 3. `left`, `fac` 같은 숫자의 의미는 oracle로 확인합니다(13절의 O03). 값의 범위는 6.4.1절이 고정합니다.
> 4. 신규 카드의 초기 상태는 type 0, queue 0, `due`는 노트의 `pos`입니다. 교사가 `pos`를 바꾸면 이벤트가 없는 카드의 순서가 바뀝니다(V1 규칙 17).
>
> ### 6.4.1 값 범위 (6.3, 6.4, 6.5 공통)
>
> 표가 말하지 않은 범위는 아래 표와 규칙이 고정합니다. 위반은 모두 `E_SCHEMA`입니다. `ts`의 하한과 상한만 `E_TS`입니다.
>
> 1. 정수는 JSON 정수입니다. `1.0`과 `true`는 정수가 아닙니다.
> 2. 정수의 범위는 -(2^53-1) 이상 2^53-1 이하입니다. JSON 구현 사이의 호환을 위해서입니다.
> 3. 부동소수 필드는 JSON 정수 표기(`2`)도 받습니다. 정규형은 `2.0`입니다.
> 4. 부동소수는 유한해야 합니다. 절댓값이 1e9 이하여야 하고, 이 검사는 반올림 전에 합니다.
> 5. 6.1절의 반올림 뒤에 아래 표의 하한과 상한을 검사합니다. `dr`이 1.0000004이면 1.0으로 반올림되어 통과합니다.
>
> | 필드 | 범위 |
> |---|---|
> | `rev.ivl`, `rev.lastivl` | 정수 한계 안의 모든 값. 0 이하는 초, 양수는 일입니다. |
> | `after.ivl` | 0 이상 |
> | `after.left` | 0 이상. 미검증입니다(O03). |
> | `after.fac` | 0 이상 10000 이하. `rev.fac`와 같습니다. 미검증입니다(O03). |
> | `after.dr` | 0 이상 1 이하 |
> | `after.dec`, `after.s`, `after.d` | 유한한 수. 이 계약은 더 좁히지 않습니다(O09). |
> | `after.lrt`, `after.pos`, `after.odue` | 0 이상 |
> | `ovr extend`의 `new`, `rev` | 0 이상. 상한은 정수 한계뿐입니다. |
>
> 범위를 넓히는 변경은 14.2절의 선택 필드 규칙처럼 검증기를 먼저 배포합니다. 좁히는 변경은 호환이 깨집니다.
>
> `ts`의 검사는 두 층입니다.
>
> 1. 줄을 읽을 때는 1 이상인지만 봅니다. 위반은 `E_SCHEMA`(V05)입니다.
> 2. 하한 1,700,000,000,000과 상한은 장치 줄 묶음을 검사하는 쪽이 봅니다. 위반은 `E_TS`입니다(6.2절, V08).
> 3. 상한은 수신 시각을 아는 검사에서만 봅니다.
> 4. 접기와 캐시 재구축은 하한과 상한을 다시 검사하지 않습니다.
>
> `after.due`의 규칙입니다.
>
> 1. `due`는 null이거나 `qu`에 맞아야 합니다. null은 모든 `qu`에서 허용합니다.
> 2. `qu`가 0이면 0 이상의 정수 position입니다.
> 3. `qu`가 1이면 0 이상의 정수 epoch 초입니다.
> 4. `qu`가 2나 3이면 실제로 있는 달력 날짜 `YYYY-MM-DD`입니다. 2026-02-30은 거부합니다.
> 5. 이 계약은 `ty`와 `qu`의 조합을 검사하지 않습니다.
>
> `undo`의 `tgt`와 `seq`의 범위(1 이상)는 6.6절이 정합니다.

- 코드 영향: `events.py` 변경 없음. 시험을 추가합니다. `rev.ivl`과 `lastivl`의 음수 허용, `after.dec`, `s`, `d`의 무범위, `ts=0` 거부(`E_SCHEMA`), `ts=1.7e12-1`이 parse는 통과하고 `check_ts_bounds`에서 `E_TS`인 경우입니다. `after.schema.json`, `common.schema.json`이 6.4.1 표와 일치하는지 대조합니다(`test_schema_agrees_with_the_parser_on_the_bad_tables`가 일부 덮음).
- 신뢰도: medium

#### CI-10 ovr op별 허용 키

- 문제: 6.5 표는 `after`와 `pe`가 sched에서만, `day`와 `off`가 bury와 extend에서만 쓰인다고 암시합니다. 그러나 다른 op에 붙은 키를 거부하는지 말하지 않습니다. bury의 `val`이 false일 때도 `day`와 `off`가 필수인지도 말하지 않습니다. 코드는 `_parse_ovr`에서 op별 `allowed`와 `required`를 구성하고(`needs_day = op in (bury, extend)`), `_check_keys`가 strict에서 허용 밖의 키를 거부합니다. bury false는 `day`를 쓰지 않고 레지스터를 지웁니다(`store/fold.py:531-537`).
- 판정: revised. contract_edit_to_match_code. 동결 차단.
- 검증 수정: 근거 파일을 `fold.py 909-913행`(계약 7.3 의사코드)에서 `src/sunreeview/store/fold.py:531-537`로 바로잡았습니다. 7번의 "표"는 op 표의 `val` 열을 가리킵니다. 8번은 "알려진 op의 모르는 키"가 아니라 "op 표에 없는 모든 키"를 버립니다. 실행 확인: strict=False에서 susp의 `day`는 버려지고 필수 키 누락은 그때도 거부됩니다. 시험 공백이 있습니다. `OVR_BAD`에 bury false에서 `day`나 `off`가 없는 줄이 없습니다.
- old_text:

> - `extend`는 누적 총량이라 last-writer로 병합됩니다. 더하기는 두 장치에서 한쪽을 잃습니다(X4).

- new_text:

> `ovr`의 키는 op마다 정해져 있습니다. 아래 표에 없는 키는 거부합니다(`E_SCHEMA`).
>
> | op | 필수 키 | 허용하는 선택 키 |
> |---|---|---|
> | `susp`, `flag`, `tag` | `v`, `seq`, `ts`, `k`, `op`, `tgt`, `val` | 없음 |
> | `bury` | 위와 같고 `day`, `off` | 없음 |
> | `sched` | 위와 같고 `after` | `pe` |
> | `extend` | 위와 같고 `day`, `off` | 없음 |
>
> 1. `bury`는 `val`이 true여도 false여도 `day`와 `off`가 필수입니다. 해제 줄도 같은 형식입니다.
> 2. 해제 줄의 `day`는 접기에 쓰이지 않습니다. 값은 6.3절의 규칙을 따릅니다.
> 3. `susp`, `flag`, `tag`에는 `after`, `pe`, `day`, `off`를 쓰지 않습니다.
> 4. `sched`에는 `day`와 `off`를 쓰지 않습니다.
> 5. `extend`에는 `after`와 `pe`를 쓰지 않습니다.
> 6. `pe`는 값이 null이어도 `sched`가 아니면 거부합니다.
> 7. `val`이 객체이면 위 op 표의 `val` 열에 적은 키만 정확히 가져야 합니다. 빠지거나 남는 키는 거부합니다.
> 8. 새 버전을 읽는 쪽(14.2절)은 위 표에 없는 키를 버립니다. 필수 키는 그때도 요구합니다.
>
> - `extend`는 누적 총량이라 last-writer로 병합됩니다. 더하기는 두 장치에서 한쪽을 잃습니다(X4).

- 코드 영향: 코드 변경 없음. `test_events.py`의 `OVR_BAD`에 `ovr_obj("bury", CARD, False)`(`day`와 `off` 없음)와 `day`만 있는 줄, extend에 `after` 또는 `pe`를 붙인 줄을 더합니다. `ovr.schema.json`이 bury false에서 `day`와 `off`를 요구하는지 `schema_lite` 시험으로 확인합니다.
- 신뢰도: high

### 5.4 G04 undo와 cfg 이벤트 규칙 (6.6-6.7)

#### CI-11 undo 중복 거부의 범위

- 문제: 6.6 규칙 4와 V09는 서버가 두 번째 undo를 거부한다고만 씁니다. 구현은 한 장치 줄 흐름 안에서만 거부합니다(`events.py:1053-1074` `_check_undo`, 시험 `test_events.py:1046`). 다른 장치가 쓴 `td` 범위는 비교하지 않습니다. 두 장치가 오프라인에서 같은 import 범위를 되돌리면 서버가 도착 순서로 하나를 거부해야 하고, 이는 6.6 규칙 6(도착 순서 무관)과 충돌합니다. 그래서 장치 간 겹침은 읽는 쪽 `double_undo` 경고로 둡니다. 시험은 `test_undo.py:261, 276`입니다. 추측입니다: 소유자가 서버 쪽 장치 간 거부를 원할 수 있습니다.
- 판정: revised. contract_edit_plus_small_code_fix. 동결 차단. V09의 거부 범위는 거부 코드 규칙입니다.
- 검증 수정: "한 장치 파일 안"은 틀린 표현입니다. 6.2는 `seq`가 월 파일과 part를 넘어 이어진다고 쓰므로 "줄 흐름은 part 파일을 이은 것"으로 씁니다. 실행 확인: import 장치 흐름에서 `td` 없는 undo(tgt=1)와 `td`=자기 장치 범위 undo(1..2)가 겹쳐도 `validate_device_stream`이 통과시킵니다. 그래서 "단일 대상과 `td` 범위 모두 같다"는 과장입니다. 11.2 V09 행(1523줄)도 함께 고쳐야 규칙 4와 어긋나지 않습니다.
- old_text:

> 4. 대상 하나에 undo는 하나입니다. 서버는 두 번째를 거부합니다. 읽는 쪽은 경고만 남깁니다.

- new_text:

> 4. 대상 하나에 undo는 하나입니다. 서버(V09)는 한 장치의 줄 흐름 안에서 같은 대상의 두 번째 undo를 거부합니다. 줄 흐름은 part 파일을 이은 것입니다. 다른 장치가 쓴 겹치는 undo는 거부하지 않습니다. 도착 순서가 결과를 바꾸면 안 되기 때문입니다. 읽는 쪽은 `double_undo` 경고만 남깁니다. 정렬 키가 나중인 undo가 두 번째입니다. 취소 집합은 합집합이라 도착 순서와 무관하게 같습니다.

- 함께 고칠 곳: 11.2 V09 행을 "한 장치의 줄 흐름 안에서 대상 하나에 undo 하나입니다. 다른 장치와의 겹침은 거부하지 않습니다."로 고칩니다.
- 코드 영향: `_check_undo`가 `td` 없는 undo와 `td`=자기 장치 범위 undo의 겹침도 거부하게 고치는 것을 권장합니다. 아니면 계약에 예외로 씁니다. 서로 다른 장치의 겹치는 `td` 범위가 각각 통과하는 시험과 위 겹침 시험을 더합니다.
- 신뢰도: high

#### CI-16 cfg val의 null 허용

- 문제: 6.7은 `val`이 null이면 키를 지운다고 쓰지만 표의 `app` 줄은 문자열만 허용합니다. 구현은 모든 키에서 null을 받습니다(`events.py:676-677`, 시험 `test_events.py:1091`). `app`은 쓴 장치별 항목을 지웁니다(`store/fold.py:551-556`). 범위 밖 scope나 타입 오류는 null이어도 거부됩니다. 실행으로 확인했습니다.
- 판정: confirmed. contract_edit_to_match_code. 동결 차단. L1 허용 값과 8.4 `app` 줄을 정합니다.
- old_text:

> | `val` | 값 | 예 | 아래 표의 타입. null이면 키를 지웁니다. |

- new_text:

> | `val` | 값 | 예 | 아래 표의 타입 또는 null입니다. null은 모든 키에서 허용하며 키를 지웁니다. `scope` 규칙은 null에도 적용합니다. `app`의 null은 쓴 장치의 항목만 지웁니다. |

- 코드 영향: 코드 변경 없음. 그러나 `tests/spec/_ref_fold.py:91-92`가 null을 `None`으로 저장해 같은 입력의 digest가 달랐습니다(`fold.app={}` 대 `ref.app={dev: None}`). CI-33과 함께 고칩니다. 7.2 표 app 행(819줄, "문자열")도 "null이면 그 장치 항목을 지웁니다"를 담습니다. `fsrs_params` 등 다른 키의 null 허용과 잘못된 scope의 null 거부 시험을 더합니다.
- 신뢰도: high

#### CI-29 7.3 2단계의 무효 undo 처리

- 문제: 7.3 2단계 의사코드는 모든 undo를 검사 없이 `(dev, lo, hi)` 범위로 넣습니다. 6.6 규칙 2, 3, 5, 8을 어기는 undo가 취소를 일으키는 것처럼 읽힙니다. 구현은 이런 undo를 무시하고 `State.invalid_undos`에 올립니다(`store/fold.py:189-257` `plan_undos`). `td`가 있는 단일 undo가 import 장치의 cfg 줄을 가리키면 파서와 V09를 통과해 접기에 도달합니다. 시험은 `test_undo.py:199, 206`입니다.
- 판정: revised. contract_edit_plus_ref_fold_update. 동결 차단 아님. 신뢰도 medium.
- 검증 수정: 제안의 freeze_reason("무효 undo를 무시해도 8.4 해시는 같다")은 L1을 통과하지 못한 입력에서 거짓입니다. 같은 장치에서 seq 1이 tgt=2를 가리키고 seq 2가 ovr인 입력을 접으면 코드는 undo를 무시하고 참조 구현은 다르게 접습니다(digest 다름). L0/L1을 통과한 줄에서만 같습니다. 코드 영향도 "없음"이 아닙니다. 7.3을 글자 그대로 옮긴 `tests/spec/_ref_fold.py:48-52`를 같이 바꿔야 합니다. 규칙 번호는 CI-30과 같게 맞춥니다(2, 3, 5, 8). `invalid`와 `dangling`, `double_undo`는 해시 입력이 아닌 진단이라는 주석을 둡니다.
- old_text:

```text
    ranges = []
    for (dev, seq), e in E.items():
        if e.k == "undo":
            ranges.append((e.td or dev, e.tgt, e.to or e.tgt))
```

- new_text:

```text
    ranges, invalid, dangling = [], [], []
    for (dev, seq), e in E.items():
        if e.k != "undo":
            continue
        tdev, lo, hi = e.td or dev, e.tgt, e.to or e.tgt
        if e.td is None and (e.tgt >= seq or e.to is not None):
            invalid.append((dev, seq))  # 6.6 규칙 3
        elif e.td is not None and not is_import(e.td):
            invalid.append((dev, seq))  # 6.6 규칙 3
        elif hi < lo:
            invalid.append((dev, seq))
        elif e.to is None and kind_at(E, tdev, lo) in ("undo", "cfg"):
            invalid.append((dev, seq))  # 규칙 2, 5, 8
        elif not has_rev_or_ovr(E, tdev, lo, hi):
            dangling.append((dev, seq))  # 규칙 7
        else:
            ranges.append((tdev, lo, hi))
    # invalid, dangling, 범위 겹침(double_undo)은 진단입니다. 해시 입력이 아닙니다.
```

- 코드 영향: `tests/spec/_ref_fold.py:48-52`를 같은 분기로 옮깁니다. `td`가 있는 단일 undo가 import 장치의 cfg 줄을 가리키는 시험과, `to < tgt`인 손으로 만든 이벤트가 `invalid_undos`에 오르는 시험을 더합니다.
- 신뢰도: medium

#### CI-30 undo 진단의 의미

- 문제: 6.6 규칙 4와 7이 읽는 쪽 처리를 덜 정합니다. 구현은 겹친 두 번째 undo를 `State.double_undos`에 올리고 취소 집합은 합집합입니다. 규칙 7은 범위 안에 `rev`나 `ovr` 줄이 하나도 없을 때만 dangling입니다(`fold.py:228-231`). 일부만 비어 있으면 dangling이 아닙니다. `td` 없는 단일 undo에서 `tgt`가 자기 `seq` 이상이면 dangling이 아니라 invalid입니다. 시험은 `test_undo.py:145, 157, 261, 276, 313`입니다.
- 판정: revised. contract_edit_to_match_code. 동결 차단 아님. 진단 이름과 표시 규칙입니다. 취소 집합은 바뀌지 않습니다.
- 검증 수정: 규칙 번호를 2, 3, 5, 8로 맞추고 `to`가 `tgt`보다 작은 undo도 invalid로 씁니다(`fold.py:219-221`). 단일 undo는 길이 1인 범위로 본다는 문장을 더했습니다. 이름은 `rebuild.py:365-367`과 같습니다. 규칙 4는 CI-11의 new_text를 씁니다.
- old_text:

> 7. 대상이 로그에 없으면 읽는 쪽이 무시하고 `dangling_undo`를 표시합니다.

- new_text:

> 7. 대상이 로그에 없으면 읽는 쪽이 무시하고 `dangling_undo`를 표시합니다. 단일 undo는 길이 1인 범위로 봅니다. 범위 안에 `rev`나 `ovr` 줄이 하나도 없을 때만 대상이 없는 것입니다. 일부만 비어 있으면 있는 줄만 취소합니다. 규칙 2, 3, 5, 8을 어기거나 `to`가 `tgt`보다 작은 undo는 취소하지 않고 `invalid_undo`로 표시합니다. 이 경우는 `dangling_undo`가 아닙니다.

- 코드 영향: 코드 변경 없음. 범위 일부만 비어 있는 range undo가 dangling이 아니라는 시험을 더합니다.
- 신뢰도: high

#### CI-31 td의 의미와 쓰는 장치

- 문제: 6.6 규칙 3의 "예외는 import 장치입니다"는 쓰는 장치와 대상 장치 중 누구를 가리키는지 모호합니다. 표의 `td` 설명은 "대상 장치 id"입니다. 구현은 `td`를 대상 장치로 읽고, `td`는 import 장치(`i-`)여야 하며, undo는 같은 학습자의 어느 장치가 써도 됩니다(`events.py:621-634`, `fold.py:206-216`, 시험 `test_events.py:972-996`, `test_undo.py:227`). 정상 장치가 가져온 학습 기록을 되돌려야 하므로 쓸모가 큽니다.
- 판정: revised. contract_edit_to_match_code. 동결 차단. 누가 `td` undo를 쓸 수 있는지가 V09의 수락 조건입니다.
- 검증 수정: "`td`가 import 장치가 아니면 undo는 무효"는 용어가 충돌합니다. 구현에서는 파서가 줄을 거부(`E_SCHEMA`)하고 `invalid_undo`는 접기 단계의 진단입니다. "서버는 `E_SCHEMA`로 거부합니다"로 고쳤습니다.
- old_text:

> 3. 대상은 같은 장치의 `seq`가 더 작은 줄입니다. 예외는 import 장치입니다. 같은 학습자의 어느 장치든 범위로 되돌릴 수 있습니다.

- new_text:

> 3. `td`가 없으면 대상은 같은 장치의 `seq`가 더 작은 줄입니다. `td`가 있으면 대상은 그 import 장치(`i-`)의 줄입니다. `td`는 대상 장치를 가리키며 쓰는 장치를 가리키지 않습니다. 같은 학습자의 어느 장치든 `td`로 import 장치의 줄을 되돌릴 수 있습니다. `td`가 import 장치가 아니면 서버는 `E_SCHEMA`로 거부합니다.

- 코드 영향: 코드 변경 없음. 일반 장치가 쓴 `td` undo를 `validate_device_stream`이 받는 시험을 더합니다.
- 신뢰도: high

#### CI-33 cfg app의 null 삭제

- 문제: 7.3 4단계 의사코드는 cfg `app`의 null을 그대로 `S.app[e.dev]`에 저장합니다. 6.7은 null이 키를 지운다고 쓰고 7.2 표는 값을 문자열로만 둡니다. 구현은 null이면 그 장치 항목을 지웁니다(`store/fold.py:551-556`). 이는 8.4 해시 입력(`dump_lines`의 `app` 줄, `fold.py:712-713`)을 바꿉니다. 시험 `test_fold.py:383`은 `app` null을 다루지 않습니다.
- 판정: revised. contract_edit_plus_ref_fold_update. 동결 차단.
- 검증 수정: 코드 영향이 "없음"이 아닙니다. 7.3을 옮긴 `tests/spec/_ref_fold.py:91-92`가 null을 `None`으로 저장해 digest가 달랐습니다. 7.2 표 app 행(819줄)은 "필요하면"이 아니라 반드시 고칩니다. 새 값은 "문자열. null이면 그 장치 항목을 지웁니다"입니다.
- old_text:

```text
            if e.key == "app":
                S.app[e.dev] = e.val
```

- new_text:

```text
            if e.key == "app":
                if e.val is None:
                    S.app.pop(e.dev, None)  # 쓴 장치의 항목만 지웁니다
                else:
                    S.app[e.dev] = e.val
```

- 코드 영향: `_ref_fold.py:91-92`를 같은 분기로 고칩니다. `app` null 삭제와 8.4 해시 반영 시험을 더합니다.
- 신뢰도: high

### 5.5 G05 파일 롤오버, 크기 한도, writer 규칙 (6.9-6.10)

#### CI-15 롤오버 경계

- 문제: 6.9는 파일이 524,288 byte에 닿기 전에 다음 part를 연다고 씁니다. 11.3은 524,288 byte와 마지막 줄 하나를 허용합니다. writer는 크기와 다음 줄의 합이 524,288 이상이면 롤오버하므로 part가 항상 524,288 미만입니다(`events.py:1143-1147`, `eventlog.py:666`, 시험 `test_events.py:300-302`, `test_eventlog.py`의 `test_T12_exact_boundary_*`). 검증기는 528,384 이상만 거부합니다. 두 값이 다른 규칙처럼 읽힙니다.
- 판정: revised. contract_edit_to_match_code. 동결 차단. CI-64와 한 묶음으로 동결합니다.
- 검증 수정: 한도는 `course.json`의 `limits.part_bytes`로 바뀝니다(438줄). 이름을 쓰고 "기본값에서 524,288 byte 미만"으로 좁혔습니다. "빈 part에는 항상 쓴다"는 `_choose_part`의 `size == 0` 분기와 맞습니다. `part_bytes`가 한 줄보다 작으면 part가 한도를 넘지만 기본값에서는 일어나지 않습니다.
- old_text:

> | 롤오버 | 파일이 524,288 byte(512 KiB)에 닿기 전에 다음 part를 엽니다. | R-git-11 (약 512 KB shard 권고) |

- new_text:

> | 롤오버 | 다음 줄을 더하면 크기가 `limits.part_bytes`(기본 524,288 byte, 512 KiB) 이상이 될 때 다음 part를 엽니다. 그래서 writer가 쓴 part는 기본값에서 524,288 byte 미만입니다. 빈 part에는 항상 씁니다. | R-git-11 (약 512 KB shard 권고) |

- 코드 영향: 없음.
- 신뢰도: high

#### CI-19 롤오버 계산 예시 (CI-15와 중복)

- 문제: 구현자 b1은 "닿기 전에"를 `should_roll_over`(현재 크기 + 다음 줄 이상 한도)로 읽었습니다. CI-15와 같은 문제입니다. 문구만으로는 기준이 현재 크기인지 더한 크기인지 알 수 없습니다.
- 판정: confirmed. editorial_only. 동결 차단 아님. 예시만 더합니다. CI-15를 먼저 적용합니다.
- old_text:

> - 이 계약의 줄은 더 큽니다. 크기 모델은 11.7절에 있습니다.

- new_text:

> - 이 계약의 줄은 더 큽니다. 크기 모델은 11.7절에 있습니다.
> - 예: part가 523,000 byte이고 다음 줄이 1,288 byte이면 합이 524,288 byte입니다. 그래서 다음 part를 엽니다.

- 코드 영향: 없음. 실행 확인: `should_roll_over(523000, 1288)`은 True이고 `(523000, 1287)`은 False입니다.
- 신뢰도: high

#### CI-20 part 번호와 99번 포화

- 문제: 6.9는 한 달 최대 99개 part라고만 씁니다. 99번 part가 찼을 때 동작이 없습니다. writer는 `EventError E_SIZE`를 내고 아무것도 쓰지 않으며 `seq`와 `ts`도 올리지 않습니다(`eventlog.py:667-671`, 시험 `test_T12_part_numbers_stop_at_99`). 추측입니다: 이벤트당 약 400 byte이면 한 달에 약 13만 줄에서 닿습니다(`test_eventlog.py:358` 주석). 드문 사용입니다.
- 판정: revised. contract_edit_to_match_code. 동결 차단으로 올렸습니다. 제안은 비차단이었습니다.
- 검증 수정: part 번호 빈틈 `E_PATH`는 거부 규칙입니다. 이 규칙은 `verify.py:263-267`과 `list_parts`에만 있고 11.2의 V01-V10에는 없습니다. 계약에 쓰면 거부 경계가 늘어 동결 항목입니다. "다음 달에 다시 쓴다"는 `ts`가 새 달로 넘어갈 때만 참입니다. 11.2 V01에 같은 규칙을 더하는 일을 서버 검증기 묶음에 알립니다.
- old_text:

> | part 번호 | 2-99. 한 달 최대 99개 | 결정 |

- new_text:

> | part 번호 | 첫 파일은 번호가 없고 이어서 2-99입니다. 한 달 최대 99개입니다. 번호가 빠지면 `E_PATH`입니다. 99번이 찼으면 writer는 `E_SIZE`를 내고 아무것도 쓰지 않습니다. `ts`가 다음 달로 넘어가면 다시 씁니다. | 결정 |

- 코드 영향: 앱 접합층이 생긴 뒤 99번 part 포화 뒤 캐시 비갱신과 다음 달 재개 시험을 더합니다.
- 신뢰도: high

#### CI-21 이른 월의 파일에 쓰기

- 문제: 6.9는 줄의 `ts` 월이 가장 새 파일의 월보다 이른 경우 어느 파일에 쓰는지 말하지 않습니다. 6.2의 `ts` 규칙으로는 일어나지 않습니다. 구현은 가장 새 파일에 붙입니다(`eventlog.py:659-662`). 검증기는 파일 월과 `ts` 월을 비교하지 않습니다.
- 판정: revised. contract_edit_to_match_code. 동결 차단 아님.
- 검증 수정: 새 문장은 6.9 표의 "월 기준: 이벤트 `ts`의 UTC 월" 행의 예외라고 밝혀야 합니다. 인용한 시험 `test_T12_clock_going_back_never_writes_an_older_month_file`(`test_eventlog.py:431`)은 이른 월 분기를 직접 시험하지 않습니다. `ts`가 `last_ts + 1`로 올라간 1월 줄이 1월 파일에 가는 것만 확인합니다.
- old_text:

> - 한 달의 `ts`가 월 경계를 넘나드는 파일은 거부하지 않습니다. 시계 변경 때문입니다.

- new_text:

> - 한 달의 `ts`가 월 경계를 넘나드는 파일은 거부하지 않습니다. 시계 변경 때문입니다.
> - 위 '월 기준'에는 예외가 하나 있습니다. writer는 가장 새 파일의 월보다 이른 월의 파일에 쓰지 않습니다. 그런 `ts`는 가장 새 파일에 붙입니다. 6.2절의 `ts` 규칙으로는 이 writer에서 생기지 않는 경우입니다.

- 코드 영향: 이른 월 분기를 직접 시험하는 시험을 `tests/spec/test_eventlog.py`에 하나 더합니다.
- 신뢰도: high

#### CI-22 append 전 LF 복구와 전송 범위

- 문제: 6.10 규칙 2는 전송한 바이트를 건드리지 않는다고 씁니다. writer는 `sync-state.json`을 읽지 않으므로 직접 검사할 수 없습니다. 마지막 LF 뒤만 자르므로(`eventlog.py` `_repair_tail_path`, `_complete_size`) 전송 범위가 항상 LF로 끝나면 구조상 안전합니다. 시험은 `test_eventlog.py:230-317`입니다.
- 판정: revised. contract_edit_to_match_code. 동결 차단 아님.
- 검증 수정: "전송 범위는 항상 LF로 끝난다"는 사실이 아니라 동기화 계층의 요구입니다. 9.4 단계 1-5는 꼬리를 보내라고만 하고 LF 경계를 말하지 않습니다. 크래시로 남은 LF 없는 조각이 꼬리에 들어갈 수 있습니다. 9.4 단계 5의 "꼬리"에 "마지막 LF까지의 완전한 줄"을 쓰도록 동기화 묶음에 알립니다.
- old_text:

> 2. append 전에 파일이 LF로 끝나는지 봅니다. 아니면 마지막 LF 뒤를 잘라냅니다. 전송한 바이트는 건드리지 않습니다.

- new_text:

> 2. append 전에 파일이 LF로 끝나는지 봅니다. 아니면 마지막 LF 뒤를 잘라냅니다. 동기화는 완전한 줄만 보내야 하고(V04, V06), 그러면 이 일이 전송한 바이트를 건드리지 않습니다. writer는 `sync-state.json`을 읽지 않습니다.

- 코드 영향: 동기화 계층(아직 없음)에서 전송 꼬리와 봉인 오프셋이 줄 경계에서 끝남을 시험으로 고정합니다.
- 신뢰도: high

#### CI-23 시작 시 복구 범위

- 문제: 6.10 규칙 4는 파일에서 마지막 `seq`와 `ts`를 복구한다고만 씁니다. 구현은 비어 있지 않은 가장 새 part 둘만 읽습니다(`eventlog.py:405-448` `recover_state`). 더 오래된 구멍은 시작 때 찾지 못합니다. part 번호 빈틈은 `E_PATH`로 시작을 거부합니다(`list_parts`). 시험은 `test_seq_hole_between_parts_is_found`, `test_T12_recovery_through_an_empty_newest_part`, `test_T12_part_gap_is_an_error`입니다.
- 판정: confirmed. contract_edit_to_match_code. 동결 차단 아님. 로컬 writer의 시작 검사 범위입니다. 비용이 이력 길이에 비례하지 않습니다.
- old_text:

> 4. 앱 시작 때 마지막 `seq`와 `ts`를 파일에서 읽어 복구합니다.

- new_text:

> 4. 앱 시작 때 비어 있지 않은 가장 새 part 둘을 읽어 마지막 `seq`와 `ts`를 복구합니다. 두 part는 `seq`와 `ts`가 이어져야 합니다. 더 오래된 part의 구멍은 전체 읽기와 verify가 찾습니다. 어느 달이든 part 번호가 빠지면 `E_PATH`로 시작을 거부합니다.

- 코드 영향: 없음. CI-20이 같은 `E_PATH` 규칙을 6.9에 쓰므로 두 곳이 같은 말을 합니다. 모순은 없습니다.
- 신뢰도: high

#### CI-25 파일 쓰기와 캐시 갱신 순서

- 문제: 6.10 규칙 5는 SQLite 캐시 갱신이 같은 프로세스의 트랜잭션이라고 씁니다. 파일 쓰기와 SQLite는 한 트랜잭션으로 묶을 수 없습니다. writer는 오프셋(`AppendResult`)만 돌려주고 캐시를 건드리지 않습니다. 순서와 장애 동작이 없습니다.
- 판정: revised. contract_edit_with_new_code. 동결 차단 아님. 캐시는 버려도 되는 파생물입니다(결정 4).
- 검증 수정: 분류를 바로잡았습니다. writer와 `update_cache`를 잇는 앱 접합 함수가 없습니다(`update_cache` 호출은 `verify.py`뿐). 코드에 없는 동작을 계약에 쓰는 것이므로 새 코드가 필요한 결정입니다. "다음 시작 때"는 "다음 증분 갱신"으로 고쳤습니다. `update_cache`는 호출할 때마다 새 줄만 읽습니다(`rebuild.py:178-203`).
- old_text:

> 5. SQLite 캐시 갱신은 같은 프로세스의 트랜잭션입니다. 파일이 원천입니다. 캐시가 틀리면 재구축으로 고칩니다(결정 4).

- new_text:

> 5. 줄을 파일에 쓰고 `fsync`한 뒤, 같은 프로세스에서 SQLite 트랜잭션으로 캐시를 갱신합니다. 파일과 SQLite를 한 트랜잭션으로 묶을 수 없습니다. 둘 사이에서 죽거나 갱신이 실패해도 다음 증분 갱신이 새 줄을 읽어 따라잡습니다(8.3절 규칙 4). 쓴 줄은 지우지 않습니다. 파일이 원천입니다. 캐시가 틀리면 재구축으로 고칩니다(결정 4).

- 코드 영향: `src/sunreeview/store/` 또는 앱 접합층에 append 뒤 `update_cache`를 부르는 함수를 추가합니다(아직 없음). 파일 쓰기 뒤 캐시 갱신 전에 중단하는 시험을 더합니다.
- 신뢰도: high

#### CI-26 Windows 잠금과 fsync

- 문제: 6.10 규칙 1과 6은 Windows 대응 잠금과 `fsync`를 미검증으로 둡니다. 구현은 POSIX `flock`만 지원하고 `fcntl`이 없으면 `WriterLock.acquire`가 `NotImplementedError`를 냅니다. 그래서 Windows에서 writer가 시작하지 않습니다. 추측입니다: Windows에서 디렉터리를 `os.open`으로 열면 실패할 수 있어 `fsync_dir`에 보호가 필요합니다. 실행해 확인하지 않았습니다.
- 판정: confirmed. contract_edit_to_match_code. 동결 차단 아님. OS별 동작입니다.
- 근거: `eventlog.py` `WriterLock.acquire`, `test_writer_lock.py:188`. `web/instance.py`는 `msvcrt` 잠금을 쓰지만 단일 실행 잠금이고 writer 잠금이 아닙니다. 13.4의 플랫폼 표는 oracle wheel 설치 범위이고 writer 지원과 별개입니다. Windows 출시 범위에는 영향이 있어 13.4 묶음에 알립니다.
- old_text:

> 6. Windows의 파일 잠금과 `fsync` 동작은 미검증입니다(K10).

- new_text:

> 6. Windows의 파일 잠금과 `fsync` 동작은 미검증입니다(K10). 현재 구현은 POSIX의 `flock`만 씁니다. Windows에서는 writer가 시작하지 않고 `NotImplementedError`를 냅니다. 잠금 없이 쓰지 않습니다. 지원 여부는 Phase 4 시험 뒤에 정합니다.

- 코드 영향: Windows 지원 때(Phase 4) `WriterLock`(msvcrt 또는 LockFileEx)과 `fsync_dir` 보호를 추가하고 `test_writer_lock.py`에 Windows 시험을 더합니다.
- 신뢰도: high

#### CI-64 part 파일의 E_SIZE 경계

- 문제: 11.3은 part 파일 한도를 "524,288 byte와 마지막 줄 하나"라고 씁니다. 6.9는 524,288 미만입니다. 검증기는 파일 크기가 `part_bytes + line_bytes`(기본 528,384) 이상일 때만 `E_SIZE`를 냅니다(`verify.py:275-277`). 표의 문구로는 정확한 경계(528,383 통과, 528,384 거부)를 알 수 없습니다.
- 판정: revised. contract_edit_to_match_code. 동결 차단. 거부 경계의 정확한 바이트 값입니다.
- 검증 수정: 근거 문장이 CI-15와 모순이었습니다. CI-15 규칙에서 writer의 최대는 524,287이고 검증기는 한 줄만큼 여유가 있습니다. 키 이름에 `limits.` 접두를 붙였습니다(436-438줄 표기). 경계 시험(528,383 통과, 528,384 `E_SIZE`)이 없습니다(`test_verify.py:192`는 `part_bytes=200`만 씁니다). 동결 전에 추가합니다. `verify.py:277`의 메시지 "the limit is"는 실제 임계값으로 고칩니다.
- old_text:

> | 이벤트 part 파일 | 524,288 byte와 마지막 줄 하나 | R-git-11 |

- new_text:

> | 이벤트 part 파일 | 크기가 `limits.part_bytes + limits.line_bytes`(기본 524,288 + 4,096 = 528,384 byte) 이상이면 `E_SIZE`입니다. writer는 기본값에서 524,288 byte 미만으로 씁니다(6.9절). | R-git-11 |

- 코드 영향: `verify.py:276-277` 메시지를 고칩니다. `tests/spec/test_verify.py`에 경계 시험 두 개를 더합니다.
- 신뢰도: high

### 5.6 G06 접기 알고리즘과 상태 모델 (7.2-7.8)

#### CI-28 fold 입력은 (장치 id, 이벤트) 쌍

- 문제: 7.3 의사코드는 `fold(files, aliases)`와 `iter_events(files)`를 쓰고 `e.dev`를 이벤트 속성으로 읽습니다. 6.2는 줄에 장치 id가 없고 경로에서 얻는다고 정합니다. 구현 `fold()`는 쌍을 받고 `fold_streams()`는 장치별 dict를 받습니다(`store/fold.py:293, 448`). 정렬 키는 `sort_key(e, dev)`입니다. 잘못된 장치 id는 `ValueError`입니다(`fold.py:312`).
- 판정: revised. contract_edit_to_match_code. 동결 차단 아님. 정렬 키 바이트, 키 `(장치, seq)`, digest 입력이 그대로입니다.
- 검증 수정: "장치별 dict도 `fold`의 입력"은 거짓입니다. 실행 확인: `fold({DEV_A:[rev]})`는 `ValueError`입니다. dict는 `fold_streams`의 입력입니다. "쌍의 순서와 중복은 상관없다"도 부정확합니다. 정규형이 같은 중복만 무시하고 내용이 다른 중복은 poisoned입니다(`fold.py:315-322`). 독립 참조 `tests/spec/_ref_fold.py:22, 59-64`는 `ref_sort_key(dev, e)`와 `(dev, e)` 쌍을 씁니다. 의사코드 전체를 이 형태로 고치면 `e.dev` 표기가 사라집니다(선택).
- old_text:

```text
def sort_key(e):  # e.dev는 파일 경로에서 얻은 문자열
    return (e.ts, e.dev.encode("ascii"), e.seq)


def fold(files, aliases):
    # files: L0과 L1 검증을 통과한 줄만 들어옵니다. 잘린 줄은 이미 빠졌습니다.

    # 1단계. 중복 제거
    E, poisoned = {}, set()
    for dev, e in iter_events(files):
```

- new_text:

```text
def sort_key(e):  # e.dev는 (장치 id, 이벤트) 쌍의 장치 id입니다. 줄에는 없고 파일 경로에서 옵니다
    return (e.ts, e.dev.encode("ascii"), e.seq)


def fold(pairs, aliases):
    # pairs: (장치 id, 이벤트) 쌍의 모음입니다. 줄에 장치 id가 없어서 쌍으로 받습니다.
    # 쌍의 순서는 상관없습니다. 정규형이 같은 중복은 한 줄로 셉니다.
    # 장치별 목록(장치 id -> 이벤트 목록)은 구현의 fold_streams가 쌍으로 풀어 넘깁니다.
    # 이벤트는 L0과 L1 검증을 통과한 줄만 들어옵니다. 잘린 줄은 이미 빠졌습니다.
    # 아래의 e.dev는 그 쌍의 장치 id입니다. 구현은 sort_key(e, dev)처럼 따로 받습니다.

    # 1단계. 중복 제거
    E, poisoned = {}, set()
    for dev, e in pairs:
```

- 코드 영향: 없음.
- 신뢰도: high

#### CI-32 tag 대상의 note alias

- 문제: 7.3 `apply_ovr`의 tag 분기는 `S.tag[(e.tgt, ...)]`에 `tgt`를 그대로 씁니다. rev 분기는 해석한 카드의 `note_id`로 leech 태그를 씁니다. note가 `aliases.json`으로 옮겨진 뒤에는 같은 note가 tag 레지스터를 둘 가집니다. 구현은 `resolve_note(e.tgt)`로 해석합니다(`fold.py:521`, `event_groups` 437). 시험 `test_aliases_redirect_cards_notes_and_bury_siblings`(`test_fold.py:420-436`)가 확인합니다.
- 판정: revised. contract_edit_to_match_code. 동결 차단. tag 레지스터 키와 8.4 digest의 노트별 태그가 달라집니다.
- 검증 수정: 7.2 표 tag 행의 키 설명도 old/new에 넣었습니다. `resolve_note`는 의사코드에 없던 이름이므로 주석으로 정의합니다. 4.4절 첫 항목은 card_key만 말하므로 note_id도 `notes` 항목으로 해석한다는 문구를 4.4 담당에게 넘깁니다. extend의 deck_id는 해석하지 않습니다.
- old_text (의사코드):

```text
    if e.op == "tag":
        S.tag[(e.tgt, e.val["n"])] = e.val["on"]
        return
```

- new_text (의사코드):

```text
    if e.op == "tag":
        n = resolve_note(e.tgt, aliases)  # aliases의 notes 항목만 따릅니다(4.4절). rev의 leech 태그와 같은 note_id입니다
        S.tag[(n, e.val["n"])] = e.val["on"]
        return
```

- old_text (7.2 표 tag 행):

> | `tag` | (note, 태그 이름) | `ovr tag`, `rev.lk` | bool |

- new_text (7.2 표 tag 행):

> | `tag` | (해석한 note_id, 태그 이름) | `ovr tag`, `rev.lk` | bool |

- 코드 영향: 없음.
- 신뢰도: high

#### CI-34 learn 버킷과 deck_day

- 문제: 7.3 의사코드는 모든 버킷을 `S.cnt`에 셉니다. 그러나 7.3 bullet과 7.5는 learn 줄이 `ms`만 더한다고 씁니다. 구현은 의사코드를 따릅니다. learn 버킷도 `cnt`에 세고(`fold.py:503-504`) `new_studied`와 `review_studied`는 learn 버킷을 읽지 않습니다. `deck_day` 행 `['deck_day', did, day, 'learn', n]`이 digest에 들어갑니다(`fold.py:716-717`, `cache.py:419, 471`). 시험 주석은 "ms only in the new/review sums"라 모호합니다(`test_fold.py:114`).
- 판정: revised. contract_edit_to_match_code. 동결 차단. 신뢰도 medium. digest 바이트가 달라지므로 소유자가 동결 때 한 번 확인합니다. 대안(learn을 `cnt`에서 빼기)은 `deck_day` 행과 캐시 표 키를 바꾸므로 권하지 않습니다.
- 검증 수정: 제안은 969줄만 고쳤습니다. 7.5절 1007줄도 같이 고쳐야 7.3과 7.5가 모순되지 않습니다. `ms`는 CI-35와 맞게 "`fq`, `did`, `day`가 있는 모든 줄이 더합니다"로 한정했습니다. 8.4 담당은 digest 입력에 `deck_day`의 bucket 열, `deck_ms`, `app` 행을 맞춥니다.
- old_text (7.3, 969줄):

> - `bucket(fq)`는 `new`는 `new`, `day`와 `review`는 `review`, `learn`은 `learn`입니다. `learn`은 `ms`만 더합니다. Anki가 intraday learning을 세지 않기 때문입니다(gap 3).

- new_text (7.3):

> - `learn` 줄도 `cnt`에 `learn` 버킷으로 세지만 한도에는 들어가지 않습니다. `bucket(fq)`는 `new`는 `new`, `day`와 `review`는 `review`, `learn`은 `learn`입니다. `new_studied`와 `review_studied`는 `learn` 버킷을 읽지 않습니다. Anki가 intraday learning을 한도에 세지 않기 때문입니다(gap 3). `ms`는 `fq`, `did`, `day`가 있는 모든 줄이 더합니다. `deck_day`의 digest에는 `learn` 행이 들어갑니다.

- old_text (7.5, 1007줄):

> - `fq=learn` 줄은 `ms`만 더합니다. 그 카드의 첫 답변이 이미 `new`로 세어졌습니다(V1:1421의 설명).

- new_text (7.5):

> - `fq=learn` 줄은 `learn` 버킷에 세지만 한도에는 들어가지 않습니다. 그 카드의 첫 답변이 이미 `new`로 세어졌습니다(V1:1421의 설명).

- 코드 영향: `tests/spec/test_fold.py`의 `test_T20_daily_counters_use_buckets_and_deck_tree`에 `st.cnt[(DECK, DAY1, 'learn')] == 1`과 digest의 learn 행 확인을 더합니다. `test_fold.py:114` 주석을 "learn은 cnt의 learn 버킷과 ms에만 들어감"으로 고칩니다. `src/`는 바꾸지 않습니다.
- 신뢰도: medium

#### CI-35 (*) 필드가 없는 줄의 counter

- 문제: 6.3 각주는 import 장치 줄에서 `fq`, `did`, `day`, `off`, `cv`, `after`가 없을 수 있다고 합니다. 7.3 의사코드는 `S.cnt[(e.did, e.day, ...)]`와 `e.bs`에서 이 필드를 그대로 씁니다. 구현은 `fq`, `did`, `day`가 모두 있을 때만 `cnt`와 `ms`를 더하고(`fold.py:502-506`), `bs`는 `day`가 있을 때만 bury합니다(494-497). 이력과 sched(`after`가 있을 때)와 `lk`는 그대로 처리합니다. 시험은 `test_fold.py:317-322`입니다.
- 판정: revised. contract_edit_to_match_code. 동결 차단. 필드가 없는 줄이 `deck_day`와 `deck_ms` 행을 바꿉니다.
- 검증 수정: 제안 주석("fq, did, day가 없는 줄은 두 곳에서 빠진다")이 부정확합니다. `bs`는 `day`만 보고 counter와 `ms`는 세 필드를 모두 봅니다. 실행 확인: `fq`가 없고 `day`가 있는 줄은 bury를 만듭니다. 주석을 규칙별로 다시 썼습니다. 접기는 `off`, `cv`를 읽지 않습니다.
- old_text:

```text
            for s in e.bs or []:
                S.bury[resolve(n + "-" + s, aliases)] = Bury(day=e.day, src="sched")
            if e.lk:
                S.tag[(n, "leech")] = True
                if e.lk == 2:
                    S.susp[c] = True
            S.cnt[(e.did, e.day, bucket(e.fq))] += 1
            S.ms[(e.did, e.day)] += e.ms
```

- new_text:

```text
            # import 장치 줄은 (*) 필드가 없을 수 있습니다. bs는 day가 있을 때만 씁니다.
            # counter와 ms는 fq, did, day가 모두 있을 때만 씁니다. lk와 sched와 이력은 그대로 씁니다.
            if e.day is not None:
                for s in e.bs or []:
                    S.bury[resolve(n + "-" + s, aliases)] = Bury(day=e.day, src="sched")
            if e.lk:
                S.tag[(n, "leech")] = True
                if e.lk == 2:
                    S.susp[c] = True
            if e.fq is not None and e.did is not None and e.day is not None:
                S.cnt[(e.did, e.day, bucket(e.fq))] += 1
                S.ms[(e.did, e.day)] += e.ms
```

- 코드 영향: 코드 변경 없음. `test_fold.py`에 `day` 없는 `bs` 줄, `fq`만 없는 줄, `did`만 없는 줄 시험을 더합니다.
- 신뢰도: high

#### CI-37 초기 sched와 덱

- 문제: 7.2 표 아래 bullet은 카드의 초기 sched의 `due`가 노트의 `pos`라고 씁니다. 그러나 접기는 덱을 읽지 않아 `pos`를 모릅니다. 구현 `initial_state(card, pos=None)`은 type 0, queue 0, `due=pos`를 돌려주고 `pos`가 없으면 `due`는 None입니다(`fold.py:121-127`). `effective_queue`는 `.qu`만 씁니다(590). 초기값은 레지스터에 쓰이지 않아 digest에도 들어가지 않습니다.
- 판정: confirmed. contract_edit_to_match_code. 동결 차단 아님.
- 검증 수정: "접기는 덱을 모릅니다"는 7.1 원칙 1과 8.3 규칙 1("덱 체크아웃이 입력")과 충돌해 보입니다. "접기 함수는"으로 한정했습니다. 7.1과 8.3 담당이 입력 문구를 같은 층위로 맞춥니다.
- old_text:

> - 초기값은 덱 저장소에서 옵니다. 카드의 초기 `sched`는 type 0, queue 0, `due`는 노트의 `pos`입니다.

- new_text:

> - 접기 함수는 덱을 모릅니다. 접기 결과에 `sched`가 없는 카드의 초기값은 type 0, queue 0입니다. `due`는 노트의 `pos`이고 읽는 쪽이 덱 저장소에서 채웁니다. `initial_state(card, pos=None)`은 `pos`가 없으면 `due`를 `None`으로 둡니다. 초기값은 레지스터에 쓰지 않으므로 digest에 들어가지 않습니다.

- 코드 영향: 없음.
- 신뢰도: high

#### CI-38 UnknownEvent의 접기 처리

- 문제: 계약은 알 수 없는 `ovr` op와 `cfg` 키의 줄을 건너뛰고 개수를 보고한다고만 씁니다(8.3 규칙 7, 14.2). 구현은 `UnknownEvent`를 접기에서 건너뛰고 `State.unknown_skipped`로 셉니다(`fold.py:343-344`). 알 수 없는 `ovr`를 가리키는 undo는 dangling이 아닙니다. 알 수 없는 `cfg`나 `k`를 가리키면 invalid입니다(`fold.py:271-278, 224`). 같은 키 중복 비교는 `UnknownEvent`의 `repr`을 씁니다(145-146). 시험은 첫 경우만 확인합니다(`test_fold.py:271-277`).
- 판정: revised. contract_edit_plus_code_fix. 동결 차단 아님. 신뢰도 medium. 알 수 없는 줄은 상태와 digest에 기여하지 않고 검증기(strict)가 main에서 막습니다.
- 검증 수정: "내용이 다른 두 줄을 구분하지 못한다"는 과장입니다. `repr`에는 `v`, `seq`, `ts`, `k`, op 또는 key 이름이 들어가므로 `ts`나 이름이 다르면 이미 poisoned입니다. 같은 `ts`와 이름에 `val`만 다른 경우만 놓칩니다. 네 번째 항목은 구현이 아직 지키지 않는 규칙이므로 코드 수정과 함께 적용하고 동결 전 완료 항목으로 추적합니다. 후속 코드 수정이 없으면 이 항목은 빼고 위험으로만 남깁니다. 범위 undo는 종류를 보지 않으므로 "줄 하나를 가리키는 undo"로 한정했습니다. `invalid_undo`와 `unknown_skipped`는 첫 사용에서 정의합니다.
- old_text:

> - 모든 지표는 유효 이벤트만 씁니다. 취소된 줄은 감사용으로만 남습니다.

- new_text:

> - 모든 지표는 유효 이벤트만 씁니다. 취소된 줄은 감사용으로만 남습니다.
> - 알 수 없는 `ovr` op와 `cfg` 키의 줄은 접기에서 건너뜁니다. 구현은 그 수를 `unknown_skipped`에 셉니다. 중복 제거 뒤의 줄 수입니다.
> - 알 수 없는 줄도 로그에 있는 줄입니다. 알 수 없는 `ovr` 줄 하나를 가리키는 `undo`는 `dangling_undo`가 아닙니다.
> - 알 수 없는 `cfg`나 알 수 없는 `k`의 줄 하나를 가리키는 `undo`는 무효입니다(6.6절 규칙 2). 구현은 `invalid_undos`에 모읍니다.
> - 알 수 없는 줄도 같은 키에 내용이 다른 줄이 둘이면 두 줄 모두 접기에서 뺍니다. 비교는 줄 전체의 정규형으로 합니다(6.1절 규칙 4). 구현은 이 비교를 아직 `ts`와 이름으로만 합니다. 후속 코드 수정 대상입니다.

- 코드 영향: `events.py`의 `UnknownEvent`에 줄 전체의 정규형 바이트 필드를 더하고 `parse_line`의 두 생성 지점(591, 670행)과 `lines.py`의 `_unknown_kind`가 채웁니다. `fold.py` `canon()`이 `repr` 대신 그 바이트를 씁니다(145-146행). 시험 두 개를 더합니다. 같은 키에 `val`만 다른 알 수 없는 ovr 줄 둘이 `integrity_errors`에 잡히는 시험입니다. 알 수 없는 cfg 줄을 가리키는 undo가 `invalid_undos`에 들어가는 시험입니다.
- 신뢰도: medium

#### CI-39 orphan 보고서와 부모 덱 전파

- 문제: 7.8 orphan 보고서와 7.5 부모 덱 전파는 덱을 알아야 하는데 접기는 덱을 모릅니다. 구현은 `orphan_cards(state, deck_cards)`를 접기와 분리한 함수로 둡니다(`fold.py:628-636`). 이 함수는 sched, susp, bury, flag, 이력의 키 중 `deck_cards`에 없는 것을 정렬해 돌려줍니다. 전파는 주입하는 `subtree(deck)` 호출 가능 객체입니다. 주지 않으면 그 덱 한 개만 셉니다(593-615). 시험은 `test_orphan_cards_keep_registers_and_are_reported`, `test_T20_daily_counters_use_buckets_and_deck_tree`입니다.
- 판정: confirmed. contract_edit_to_match_code. 동결 차단 아님. orphan 목록과 전파는 digest 입력이 아닙니다.
- 검증 수정: CI-37과 같이 "접기는"을 "접기 함수는"으로 바꿨습니다. 7.5절 1008행 "부모 덱 전파는 덱 트리에서 계산합니다"와 합칩니다. `src/` 다른 곳에 orphan 사용처가 없습니다. 보고서는 읽는 쪽이 아직 없는 기능입니다.
- old_text:

> - 이벤트의 card_key가 덱에 없으면 레지스터는 그대로 둡니다. 큐에서만 뺍니다(keep-if-history. V1 규칙 5).
> - orphan 보고서는 `aliases.json`으로 이동을 따라간 뒤에도 없는 card_key를 모읍니다(H9).

- new_text:

> - 이벤트의 card_key가 덱에 없으면 레지스터는 그대로 둡니다. 큐에서만 뺍니다(keep-if-history. V1 규칙 5).
> - orphan 보고서는 `aliases.json`으로 이동을 따라간 뒤에도 없는 card_key를 모읍니다(H9). 접기가 alias를 먼저 해석합니다.
> - 접기 함수는 덱을 모릅니다. orphan 목록은 별도 함수 `orphan_cards(state, deck_cards)`가 만듭니다.
> - 이 함수는 `sched`, `susp`, `bury`, `flag`, 이력에 키가 있고 `deck_cards`에 없는 card_key를 정렬해 돌려줍니다. 태그는 note 단위라 제외합니다.
> - 부모 덱 전파도 읽는 쪽이 넘기는 `subtree(deck)` 함수가 합니다. 이 함수는 `deck` 자신을 포함한 deck_id를 돌려줍니다.
> - `subtree`를 주지 않으면 `new_studied`와 `review_studied`는 그 덱 한 개만 셉니다.

- 코드 영향: 없음.
- 신뢰도: high

#### CI-40 시험 배치 보고 (계약 수정 없음)

- 문제: 구현자는 T23과 T11을 접기 시험 묶음에서 다루지 않았고 공유 helper `tests/spec/_fold_helpers.py`를 추가했다고 보고했습니다. 계약 모호점이 아니라 시험 배치 보고입니다.
- 판정: confirmed. already_consistent. 동결 차단 아님. 계약 수정이 없습니다.
- 근거: T11은 `test_eventlog.py:230, 243, 259, 273, 284, 299, 317`, `test_cache_rebuild.py:612`, `test_verify.py:200`, `test_events.py:334`에 있습니다. T23은 `test_cache_rebuild.py:87, 95, 284`, `test_incremental.py:124, 167`, `test_verify.py:445`에 있습니다. 17절에 시험 위치 열을 더한다면 이 목록을 씁니다. 이번 동결의 조건은 아닙니다.
- old_text: 없음.
- new_text: 없음.
- 코드 영향: 없음.
- 신뢰도: high

### 5.7 G07 재구축, 캐시, verify, digest (8.2-8.4)

적용 순서 주의입니다. CI-61을 먼저, CI-36을 그다음에 적용합니다. 둘은 8.4 digest 정의의 인접한 항목을 고칩니다.

#### CI-36 digest의 바이트 형식

- 문제: 8.4는 digest 입력만 나열하고 바이트 형식(줄 모양, 직렬화, 정렬, LF 처리)을 정하지 않았습니다. 구현은 `fold.dump_lines()`와 `cache.digest_lines()`가 같은 형식을 씁니다. 줄은 JSON 배열이고 정렬 뒤 줄마다 LF를 붙여 sha256에 넣습니다. 마지막 줄 뒤에도 LF가 있습니다(`fold.py:727-733`). 시험은 `test_cache_digest_equals_the_digest_of_the_fold`(`test_cache_rebuild.py:78`), `test_digest_survives_the_float_round_trip_through_sqlite_text`(827)입니다. 별도 digest 형식을 정의한 문서는 없어 충돌은 없습니다.
- 판정: revised. contract_edit_to_match_code. 동결 차단. 장치 사이에서 비교하는 값의 해시 입력입니다.
- 검증 수정: 부동소수 규칙이 불완전했습니다. `format_float`(`events.py:835-850`)는 끝의 0을 지우고 지수 표기를 쓰지 않으며 항상 `.`을 붙이고 `-0.0`을 `0.0`으로 씁니다. 실행 확인: 2.5, 3.0, 1e-7, -0.0, 0.1234567은 `2.5`, `3.0`, `0.0`, `0.0`, `0.123457`입니다. 파일에 정수 2로 있는 `after.s`도 digest에는 `2.0`입니다. 문자열은 `json.dumps(ensure_ascii=False)`라 따옴표, 역슬래시, 제어 문자는 JSON 이스케이프합니다. old_text는 1122줄만이 아니라 1123줄("오늘" 설명)까지 넓혔습니다. 그렇지 않으면 오늘 dump 설명 뒤에 불릿이 홀로 남습니다.
- old_text:

> - 줄은 정렬 키 순으로 모아 `sha256`을 구합니다.
> - "오늘"에 따라 달라지는 값(유효 bury, 오늘의 한도)은 digest에서 뺍니다. `today`를 인자로 받은 별도 dump로 비교합니다.

- new_text (산문):

> - 각 레코드는 JSON 배열 한 줄입니다. 객체 키는 정렬하고 공백을 두지 않습니다.
> - 문자열은 UTF-8 그대로 씁니다. ASCII 밖 문자는 이스케이프하지 않습니다. 따옴표, 역슬래시, 제어 문자는 JSON 규칙으로 이스케이프합니다.
> - 부동소수는 소수점 아래 6자리로 반올림합니다. 끝의 0은 지우고, 지수 표기를 쓰지 않으며, 항상 `.`을 붙입니다. `-0.0`은 `0.0`입니다. 예: `2.5`, `3.0`.
> - `after`의 `s`, `d`, `dr`, `dec`는 파일에 정수로 적혀 있어도 부동소수로 씁니다.
> - `after` 객체는 `ty`, `qu`, `due`, `ivl`, `fac`, `left`, `s`, `d`를 항상 씁니다. `dr`, `dec`, `lrt`, `pos`, `odue`는 값이 있을 때만 씁니다.
> - 줄을 문자열 순서(코드포인트 순서)로 정렬합니다. 이 순서는 UTF-8 바이트 순서와 같습니다.
> - 줄마다 UTF-8 바이트 뒤에 LF 한 바이트를 붙여 `sha256`에 차례로 넣습니다. 마지막 줄 뒤에도 LF가 있습니다. 결과는 소문자 hex 64자입니다.
> - 레코드가 없으면 빈 입력의 `sha256`입니다.
> - 카드 키는 `aliases.json`을 적용한 값입니다. 덱에만 있고 이벤트가 닿지 않은 카드는 넣지 않습니다.
> - fork 목록과 진단(integrity, 두 번째 undo, 건너뛴 수)은 digest에 넣지 않습니다.
> - "오늘"에 따라 달라지는 값(유효 bury, 오늘의 한도)은 digest에서 뺍니다. `today`를 인자로 받은 별도 dump로 비교합니다.
>
> 레코드 모양입니다.

new_text의 레코드 모양 블록입니다.

```text
["card",<card_key>,{"bury":null|{"day":<날짜>,"src":"user"|"sched"},"flag":null|<int>,"lapses":<int>,"reps":<int>,"sched":null|<after>,"susp":null|<bool>}]
["tag",<note_id>,<태그 이름>,<bool>]
["cfg",<key>,<scope>,<값>]
["app",<장치 id>,<문자열>]
["ext",<deck_id>,<날짜>,{"new":<int>,"rev":<int>}]
["deck_day",<deck_id>,<날짜>,<구간>,<int>]
["deck_ms",<deck_id>,<날짜>,<int>]
```

> 오늘 dump는 같은 직렬화 규칙을 쓰고 digest에 넣지 않습니다. 줄 종류는 셋입니다.

```text
["queue",<card_key>,<큐>]
["limit",<deck_id>,{"new":<int>,"rev":<int>}]
["studied",<deck_id>,<구간>,<int>]
```

> `queue`의 값은 `qu` 정수, `"suspended"`, `"buried-user"`, `"buried-sched"` 중 하나입니다. `limit`과 `studied`는 `today`와 같은 날짜의 값만 넣습니다.

- 코드 영향: 없음. `fold.py`의 `dump_lines`/`digest`와 `cache.py`의 `digest_lines`/`cache_digest`/`today_dump`가 이미 이 형식입니다. 작은 fixture의 digest 16진수 값을 고정하는 golden 시험을 `test_cache_rebuild.py`에 더합니다.
- 신뢰도: high

#### CI-61 digest 입력 범위

- 문제: 8.4 digest 입력 목록에 `app`, `deck_ms`, 원본 bury 레지스터(`{day, src}`)가 없는데 구현 digest는 이를 넣습니다(`fold.py:686-724`, `cache.py:446-475`). `deck_day`가 구간별 답변 수라는 정의도 없습니다. 캐시 digest는 SQLite 표에서 읽고 접기 digest와 갱신마다 비교합니다(B9).
- 판정: revised. contract_edit_to_match_code. 동결 차단. 어떤 레지스터가 digest에 들어가는지는 해시 입력 범위입니다.
- 검증 수정: "learn 구간 수도 digest에 들어간다"는 7.3(969줄)과 7.5(1007줄)의 "`ms`만 더합니다"와 문구가 충돌해 보입니다. 7.3 의사코드(885줄)는 learn도 셉니다. 이 문구를 한도 계산 기준의 말로 풀었습니다. CI-34와 같은 결정입니다.
- old_text:

> - 입력은 카드별 `{sched, susp, bury, flag, reps, lapses}`, 노트별 태그, `cfg`, `ext`, `deck_day`의 canonical dump입니다.

- new_text:

> - 입력은 일곱 종류 레코드의 canonical dump입니다. 카드별 `{sched, susp, bury, flag, reps, lapses}`, 노트별 태그, `cfg`, `app`, `ext`, `deck_day`, `deck_ms`입니다.
> - `bury`는 레지스터 값 `{day, src}`를 그대로 넣습니다. 오늘에 따라 바뀌는 유효 bury는 넣지 않습니다.
> - `deck_day`는 덱, 날짜, 구간(`new`, `review`, `learn`)별 답변 수입니다. `deck_ms`는 덱, 날짜별 `ms` 합계입니다.
> - 7.3절 의사코드는 `learn` 구간 수도 셉니다. 그 수도 digest에 들어갑니다. 한도 계산에는 쓰지 않습니다. 7.3절과 7.5절의 "`ms`만 더합니다"는 한도 계산 기준의 말입니다.
> - 캐시 표에서 읽은 digest와 접기 결과의 digest는 갱신마다 같아야 합니다(B9). 다르면 전체 재구축입니다.

- 코드 영향: 없음. `test_cache_digest_equals_the_digest_of_the_fold`, `test_effective_bury_depends_on_today_but_the_digest_does_not`가 지킵니다.
- 신뢰도: high

#### CI-55 증분 갱신의 prefix 불일치

- 문제: 8.3 규칙 4는 prefix가 다른 파일만 처음부터 다시 읽는다고 합니다. 구현은 prefix 불일치나 파일 소실 때 캐시 전체를 재구축합니다(`rebuild.py` `_NeedFull`, `RebuildReport.fallback_full=True`). 새 파일과 새 줄은 증분으로 읽습니다.
- 판정: confirmed. contract_edit_to_match_code. 동결 차단 아님. 캐시는 버려도 되는 파일이고 digest가 같습니다. 이유는 불일치 파일의 옛 줄이 `events` 표와 묶음 index에 이미 있어 그 줄만 빼려면 별도 삭제 경로가 필요하기 때문입니다.
- 근거: `rebuild.py:211-212, 248-250, 265-269`, 시험 `test_a_file_that_was_written_back_triggers_a_full_rebuild`(`test_cache_rebuild.py:532`), `test_same_size_but_other_bytes_is_a_prefix_mismatch`(544), `test_a_file_that_disappeared_triggers_a_full_rebuild`(558), `test_receive_remote_file_replacing_with_other_bytes_rebuilds_the_cache`(930). 8.2 다이어그램의 B12 간선 수정이 필요하면 8.2 묶음과 조율합니다.
- old_text:

> 4. 증분 갱신은 파일마다 `(size, 소비한 prefix의 sha256)`을 저장합니다. prefix 해시가 다르면 그 파일을 처음부터 다시 읽습니다(M2).

- new_text:

> 4. 증분 갱신은 파일마다 `(size, 소비한 prefix의 sha256)`을 저장합니다. 파일이 그 prefix로 시작하면 새 완전한 줄만 읽습니다. 처음 보는 파일은 처음부터 읽습니다. prefix가 다르거나 저장된 파일이 사라졌으면 캐시 전체를 다시 만듭니다(B12, M2). 그 파일만 다시 읽지 않습니다. 이미 접은 그 파일의 줄이 `events` 표와 묶음 index에 있기 때문입니다. 이런 일은 파일을 덮어쓴 드문 경우에만 생깁니다. digest는 어느 쪽이든 같습니다.

- 코드 영향: 없음.
- 신뢰도: high

#### CI-56 증분 접기의 단위

- 문제: 8.3 규칙 5는 영향받은 카드만 다시 접고 카드별 이벤트 인덱스를 둔다고 합니다. 구현자 보고는 낡았습니다. 현재 `store/incremental.py`는 줄마다 묶음(`evgroup`)을 두고 닿은 묶음만 `fold_group`으로 다시 접습니다. 묶음은 카드만이 아니라 노트 태그, 덱-날짜 한도와 counter, cfg 키, app 장치를 포함하고 정렬 키 비교 조건은 쓰지 않습니다.
- 판정: confirmed. contract_edit_to_match_code. 동결 차단 아님. 결과는 전체 접기와 같은 digest여야 합니다(8.5 규칙 6, T23).
- 근거: 시험 `test_T23_an_update_refolds_only_the_touched_groups_not_the_history`(`test_incremental.py:218`), `test_T23_an_update_never_calls_the_full_fold`(236), `test_a_sibling_bury_written_by_another_card_is_refolded_with_the_sibling`(259), `test_an_undo_in_one_update_lifts_lines_of_other_cards_and_notes`(298). 10만 이벤트 비용은 측정하지 않아 K9에 남깁니다. 코드의 묶음 종류는 c, n, x, s, g, a와 건너뛴 줄용 u입니다(`fold.py:403-444`).
- old_text:

> 5. 새 이벤트의 정렬 키가 이미 접은 이벤트보다 앞서면, 영향받은 카드만 모든 이벤트로 다시 접습니다. 캐시가 카드별 이벤트 인덱스를 가집니다.

- new_text:

> 5. 증분 갱신은 새 줄이 닿는 레지스터 묶음만 그 묶음의 모든 줄로 다시 접습니다. 새 줄의 정렬 키가 앞서는지는 따지지 않습니다. 묶음은 다섯 종류입니다.
>    - 카드: `sched`, `susp`, `bury`, `flag`, 이력.
>    - 노트: 태그.
>    - 덱과 날짜: `ext`, 일일 counter.
>    - `cfg` 키와 scope.
>    - `app` 장치.
>
>    형제 bury를 쓴 `rev`는 형제 카드의 묶음에도 닿습니다. 캐시가 줄마다 묶음 목록(index)을 가집니다. 취소 집합은 전역 값입니다. undo 줄만으로 다시 계산하고 범위가 바뀐 줄의 묶음도 다시 접습니다. `aliases.json`이 바뀌면 저장된 줄 전체를 다시 접습니다. 이때 파일은 읽지 않습니다. 같은 키에 내용이 다른 줄이 생기면 두 줄의 묶음을 모두 다시 접습니다. 10만 이벤트에서의 비용은 측정하지 않았습니다. 미검증입니다(K9).

- 코드 영향: 없음. 규칙 8의 캐시 표 목록에 `evgroup`, `cancel`, `files`, `issues` 표가 빠져 있으므로 `card-db-schema.md`를 다시 쓰는 묶음이 함께 반영합니다.
- 신뢰도: high

#### CI-57 알 수 없는 k의 두 층

- 문제: 8.3 규칙 7은 알 수 없는 `k`를 건너뛴다고 하고 14.2는 새 `k`에 `v`를 올린다고 합니다. 정상 쓰기에서는 알려진 `v`의 알 수 없는 `k`가 나오지 않습니다. 구현은 엄격(검증기)에서 `E_SCHEMA`로 거부하고, 재구축(`store/lines.py` `parse_stored_line`)은 `UnknownEvent`로 건너뛰고 셉니다. 시험은 `test_unknown_ovr_ops_cfg_keys_and_kinds_are_skipped_and_counted`, `test_T19_unknown_keys_and_cfg_keys_outside_the_table_are_E_SCHEMA`입니다.
- 판정: confirmed. contract_edit_to_match_code. 동결 차단 아님. 읽는 쪽의 방어 동작이고 거부 코드는 V05가 이미 정합니다. 알 수 없는 `k`는 6.2절 `k` 열거값(571줄) 밖의 값이라 V05에 포함됩니다.
- old_text:

> 7. 알 수 없는 `k`는 건너뜁니다. 건너뛴 수를 보고합니다. 알 수 없는 `v`는 재구축을 멈추고 "앱 업데이트 필요"를 표시합니다(M4, 14절).

- new_text:

> 7. 알 수 없는 `ovr` op, 알 수 없는 `cfg` 키, 알려진 `v`의 알 수 없는 `k`는 건너뜁니다. 건너뛴 수를 보고합니다. 새 `k`는 14.2절에 따라 `v`를 올리므로 정상 쓰기에서는 나오지 않습니다. 건너뛰는 것은 읽는 쪽의 방어입니다. 검증기는 알 수 없는 `k`를 `E_SCHEMA`로 거부합니다(V05). 알 수 없는 `v`는 `k`보다 먼저 판정합니다. 재구축을 멈추고 "앱 업데이트 필요"를 표시합니다(M4, 14절).

- 코드 영향: 없음. 14.2 옛 앱 항목 2에도 같은 문구를 맞춥니다(14절 묶음).
- 신뢰도: high

#### CI-58 verify의 L1-L3 코드

- 문제: 8.4는 L2 실패 코드, L3 코드, fold 진단 코드를 정하지 않았고 L1 목록에 `E_FORMAT`이 없습니다. 구현은 `E_CACHE`(L2 불일치, 손상된 캐시), `W_REPLAY`(L3 불일치, 경고), `W_FOLD`(fold가 본 문제, 경고)를 씁니다(`verify.py:43-60, 295-300, 470-485`). 새 `v`는 L1에서 `E_FORMAT`이고 L2에서 재구축이 멈춥니다. 같은 `(장치, seq)`의 중복은 `E_SEQ`입니다.
- 판정: confirmed. contract_edit_to_match_code. 동결 차단 아님. 세 코드는 로컬 verify 전용이고 서버는 이 코드로 거부하지 않습니다. 11.3절 표에 넣지 않습니다.
- 근거: `verify.py:469, 554`(E_CACHE), `490`(E_FORMAT), `518`(W_FOLD), `713`(W_REPLAY). 시험 `test_L1_a_newer_event_version_is_reported_with_E_FORMAT`(`test_verify.py:324`), `test_T14_same_device_and_seq_with_other_content_is_E_SEQ_and_a_fold_warning`(235).
- old_text:

> | L1 | 이벤트 | 스키마, `seq` 연속, `ts` 증가, 중복 키, undo 대상 존재 | `E_SEQ`, `E_TS`, `E_SCHEMA` |
> | L2 | 재구축 동치 | 전체 재구축 digest와 증분 캐시 digest가 같음. 연속 두 번 재구축한 digest가 같음 | 캐시 폐기 후 전체 재구축 |
> | L3 | 스케줄러 replay (선택) | 같은 장치의 연속 `rev`를 스케줄러로 다시 계산해 `after`와 비교 | 경고만 |

- new_text:

> | L1 | 이벤트 | 스키마, `seq` 연속, `ts` 증가, 중복 키, undo 대상 존재 | `E_SEQ`, `E_TS`, `E_SCHEMA`, `E_FORMAT` |
> | L2 | 재구축 동치 | 전체 재구축 digest와 증분 캐시 digest가 같음. 연속 두 번 재구축한 digest가 같음 | `E_CACHE`, `E_FORMAT`. 캐시 폐기 후 전체 재구축 |
> | L3 | 스케줄러 replay (선택) | 같은 장치의 연속 `rev`를 스케줄러로 다시 계산해 `after`와 비교 | `W_REPLAY`. 경고만 |
>
> 로컬 verify의 코드 설명입니다. `E_CACHE`, `W_REPLAY`, `W_FOLD`는 로컬 전용입니다. 서버는 이 코드로 거부하지 않습니다.
>
> - `E_CACHE`는 L2의 불일치와 손상된 캐시 파일입니다. 오류이고 종료 코드가 1입니다.
> - `W_REPLAY`는 L3의 불일치입니다. 경고이고 종료 코드를 바꾸지 않습니다.
> - `W_FOLD`는 접기가 본 문제입니다. integrity 오류, 두 번째 undo, 대상 없는 undo, 취소할 수 없는 줄의 undo입니다. L1이 같은 문제를 오류로 보고하므로 경고입니다.
> - `E_FORMAT`은 현재 앱보다 새 이벤트 `v`입니다. L2에서는 재구축이 멈추고 "앱 업데이트 필요"를 냅니다.
> - 같은 `(장치, seq)`가 두 줄이면 `seq`가 이어지지 않으므로 L1은 `E_SEQ`입니다.

- 코드 영향: 없음. E_SEQ와 E_FORMAT의 L1 적용은 V07, V14와 같아야 합니다.
- 신뢰도: high

#### CI-59 verify CLI 인자

- 문제: 8.4는 verify CLI 인자를 정하지 않았습니다. 구현은 `sunreeview verify [--level L0..L3] [--cache PATH] [--repair] RECORDS`입니다(`cli.py:31-58`). `--cache`가 없으면 L2는 두 번의 전체 재구축, 입력 순서를 바꾼 fold, 임시 폴더에서 파일을 조각으로 키우며 만든 증분 캐시를 비교합니다(`verify.py` `_simulate_incremental`). 구현자 보고의 "증분 캐시가 없어 비교하지 못함"은 낡았습니다. `--repair`는 잘못된 캐시를 지우고 재구축합니다. 그 실행도 `E_CACHE`이므로 종료 코드 1이고 다음 실행이 0입니다(`test_cli_cache_and_repair_options`).
- 판정: confirmed. contract_edit_to_match_code. 동결 차단 아님. L3는 CLI에서 스케줄러가 없어 건너뜁니다.
- 검증 참고: `--repair`는 `--cache`와 함께 쓴다는 문장은 CLI가 강제하지 않습니다. `--cache` 없이 `--repair`만 주면 아무 일도 하지 않고 오류도 없습니다(`cli.py:31-58`). L2의 "오늘"은 UTC 날짜입니다. 7.5절 rollover 기준과 다를 수 있어 7.5 묶음이 정합니다.
- old_text:

> digest 정의입니다.

- new_text (산문, 8.4 표 아래 새 문단):

> verify CLI입니다. 형식은 아래와 같습니다.

```text
sunreeview verify [--level L0|L1|L2|L3] [--cache <캐시 파일>] [--repair] <records 폴더>
```

> - `<records 폴더>`는 `events/<장치 id>/`를 가진 폴더입니다. 기본 수준은 L1입니다. 수준은 누적입니다.
> - `--cache`는 선택입니다. 주면 L2가 그 캐시 파일을 전체 재구축과 비교합니다. 파일이 없거나 뒤처진 캐시는 위반이 아닙니다.
> - `--cache`가 없으면 L2는 임시 폴더에서 파일을 조각으로 키우며 증분 캐시를 만들어 비교합니다. 입력 폴더는 바꾸지 않습니다.
> - `--repair`는 `--cache`와 함께 씁니다. 잘못된 캐시를 지우고 전체 재구축합니다. `--repair`가 없으면 캐시 파일을 바꾸지 않습니다.
> - 수리한 실행도 `E_CACHE`를 보고하므로 종료 코드는 1입니다. 다음 실행이 0입니다.
> - 종료 코드는 위반이 없으면 0, 있으면 1, 사용법 오류는 2입니다. 경고는 종료 코드를 바꾸지 않습니다.
> - L2의 "오늘" 비교는 실행 시점의 UTC 날짜를 씁니다.
>
> digest 정의입니다.

- 코드 영향: 없음.
- 신뢰도: high

#### CI-60 L3 허용 오차와 건너뛰기 조건

- 문제: 8.4는 L3 허용 오차를 "모르겠습니다"로 두었고 스케줄러 입력 모양과 건너뛰는 조건이 불완전합니다. 구현은 `replay(이전 after, rev)` 콜백을 받고 없으면 L3를 건너뜁니다. 기본 허용 오차는 0이고 6자리 반올림 여유 5e-7만 더합니다(`verify.py` `_close`). 건너뛰는 조건은 카드에 sched를 쓴 장치가 둘 이상, 이전 after와 이번 rev 사이에 cfg `fsrs_params`, `fsrs`, `dr`가 바뀜, sched가 import인 rev입니다. 취소된 줄은 뺍니다.
- 판정: revised. contract_edit_to_match_code. 동결 차단 아님. L3는 선택 검사이고 경고만 냅니다. 신뢰도 medium. 최종 값은 O09 측정 뒤에 정합니다. 추측입니다: Rust f32와 Python f64 차이로 0은 너무 엄격할 수 있습니다. 측정하지 않았습니다.
- 검증 수정: "반올림한 값으로 비교한다"는 코드와 다릅니다. `_close`는 반올림하지 않고 `abs(left-right) > tolerance + 5e-7`이면 불일치입니다. cfg 조건은 이전 `after`가 있을 때만 적용됩니다(`verify.py:704`). 첫 답변은 비교합니다. "쓴 장치"에는 rev의 `after`뿐 아니라 `ovr sched`도 들어갑니다(692-696, 718-719).
- old_text:

> L3의 허용 오차는 정하지 않았습니다. 모르겠습니다. oracle 측정 뒤에 수치로 정합니다(S13, 13절의 O09).
> L3가 불일치를 내는 정상 사례가 둘 있습니다. 두 장치가 끼어든 카드와 파라미터를 바꾼 뒤의 카드입니다. L3는 그 경우를 건너뜁니다.

- new_text:

> L3는 스케줄러가 있을 때만 돕니다. 스케줄러는 `replay(이전 after, rev)`가 새 `after`를 돌려주는 함수입니다. 없으면 L3는 건너뜁니다. 지금 CLI에는 스케줄러가 없습니다.
> 부동소수는 차이의 절댓값이 허용 오차 + 5e-7 이하이면 같다고 봅니다. 5e-7은 6자리 반올림 여유입니다. 허용 오차의 임시 기본값은 0이고 인자로 바꿉니다.
> 최종 값은 oracle 측정 뒤에 정합니다(S13, 13절의 O09). 추측입니다: Rust f32와 Python f64 차이로 0은 너무 엄격할 수 있습니다. 미검증입니다.
> L3가 불일치를 내는 정상 사례가 있습니다. L3는 아래 경우를 건너뜁니다.
> - 한 카드에 `sched`를 쓴 장치가 둘 이상이면 그 카드의 모든 `rev`를 건너뜁니다. `rev`의 `after`와 `ovr sched`가 쓰기입니다.
> - 이전 `after`가 있고 그 뒤 이번 `rev` 앞에 `cfg`의 `fsrs_params`, `fsrs`, `dr`가 바뀌었으면 이번 `rev`를 건너뜁니다. scope는 가리지 않습니다.
> - `sched`가 `import`인 `rev`는 건너뜁니다.
> - 취소된 줄은 비교에서 뺍니다.
> L3의 불일치는 `W_REPLAY` 경고입니다.

- 코드 영향: 없음. 시험 `test_L3_tolerance_applies_to_floats`(`test_verify.py:532`), `test_L3_skips_the_answer_after_a_parameter_change`(544), `test_L3_ignores_cancelled_answers_and_cards_with_two_devices`(568)가 지킵니다.
- 신뢰도: medium

#### CI-62 로컬 E_TS의 시계 기준

- 문제: 6.2와 11.2의 `ts` 상한은 "수신 시각 + 10분"인데 로컬 verify에는 수신 시각이 없습니다. 구현은 실행 시점의 벽시계를 씁니다(`verify(now_ms=...)`, CLI는 실제 시계, `verify.py:179`). 시계 오류 줄은 전송 전에 다시 쓸 때까지 로컬 `E_TS`입니다. 시험은 고정 `now_ms`를 넘깁니다(`test_T15_a_future_ts_beyond_ten_minutes_is_E_TS`).
- 판정: confirmed. contract_edit_to_match_code. 동결 차단 아님. 상한 10분과 `E_TS`는 그대로입니다. 추측입니다: 시계가 뒤로 가지 않는다는 가정입니다.
- 참고: 6.2의 `ts` 쓰기 규칙은 캐시의 최대 `ts`에 1을 더합니다. 다른 장치의 `ts`가 벽시계보다 10분 넘게 앞서면 새 줄이 로컬 `E_TS` 상한을 넘길 수 있습니다. 6.2와 9.8(시계) 묶음이 이 경우를 다루는지 확인합니다.
- old_text:

> - 상한을 넘은 줄은 아직 전송 전입니다. 앱은 전송 전 줄의 `ts`만 순서를 지키며 다시 쓸 수 있습니다. 전송한 줄은 고치지 않습니다.

- new_text:

> - 상한을 넘은 줄은 아직 전송 전입니다. 앱은 전송 전 줄의 `ts`만 순서를 지키며 다시 쓸 수 있습니다. 전송한 줄은 고치지 않습니다.
> - 서버의 수신 시각은 서버가 요청을 받은 시각입니다. 로컬 verify는 수신 시각 자리에 실행 시점의 벽시계를 씁니다.
> - 로컬 verify의 상한 `E_TS`는 전송 전에 고쳐야 한다는 뜻입니다. 고치기 전에는 보내지 않습니다.
> - 시계가 뒤로 가지 않으면 서버를 통과한 줄은 나중의 로컬 verify도 통과합니다.
> - 시험은 고정 시각을 인자로 넘깁니다. CLI는 실제 시계를 씁니다.

- 코드 영향: 없음.
- 신뢰도: high

#### CI-63 td undo 대상 부재의 L1 판정

- 문제: 6.6 규칙 7은 대상이 없는 undo를 읽는 쪽이 무시하고 `dangling_undo`로 표시한다고 하고, 8.4 L1은 "undo 대상 존재"를 검사합니다. 구현은 fold가 대상 없는 undo를 dangling으로만 표시하고, L1은 `td`가 있는 undo의 범위에 rev나 ovr 줄이 없으면 `E_SCHEMA`입니다(`verify.py:340-356`). 대상 장치 파일이 아직 오지 않은 폴더에서는 로컬 L1이 거짓 오류를 낼 수 있습니다. 시험은 `test_L1_import_device_undo_range_must_hit_a_line`(`test_verify.py:306`), `test_L1_an_undo_with_a_huge_range_and_no_target_is_reported_quickly`(753)입니다.
- 판정: revised. contract_edit_to_match_code. 동결 차단. V09의 거부 조건입니다. 신뢰도 medium.
- 검증 수정: 검증기는 `td`가 있는 undo만 `E_SCHEMA`로 거부하는 것이 아닙니다. `td`가 없는 undo도 같은 장치에 대상이 없으면 거부하고(`events.py:1070-1071`), 대상이 rev나 ovr가 아니면 거부하며(1072-1073), 대상에 이미 undo가 있거나 `td` 범위가 겹치면 거부합니다(1064-1068). 서버 V09가 같은 규칙인지는 서버 구현이 repo에 없어 추측입니다. 11.2 V09 묶음이 "경고만" 또는 "보류"로 정하면 충돌합니다.
- old_text:

> 7. 대상이 로그에 없으면 읽는 쪽이 무시하고 `dangling_undo`를 표시합니다.

- new_text:

> 7. 대상이 로그에 없으면 읽는 쪽이 무시하고 `dangling_undo`를 표시합니다. 검증기는 다르게 다룹니다. `td`가 없는 undo는 같은 장치에 `seq`가 더 작은 `rev`나 `ovr` 줄이 있어야 합니다. `td`가 있는 undo는 범위(`tgt`부터 `to`까지)에 그 장치의 `rev`나 `ovr` 줄이 하나라도 있어야 합니다. 어긴 줄은 `E_SCHEMA`로 거부합니다. 로컬 L1도 같습니다. 추측입니다: 서버 V09도 같은 규칙입니다. 대상 장치 파일이 아직 없는 폴더에서는 거짓 오류가 날 수 있습니다. 그래서 L1은 동기화(9.4절)를 마친 폴더에서 실행합니다.

- 코드 영향: 없음.
- 신뢰도: medium

#### CI-65 정수 card id 부여

- 문제: 8.3 규칙 2는 "`sorted(card_key)`의 순번"만 말하고 시작 값, 카드 집합, 증분 갱신 때의 동작을 정하지 않았습니다. 구현은 1부터 시작하고, 카드 집합은 이벤트가 닿은 카드와 덱 체크아웃 카드의 합집합이며(`cache.py:346-395`), 증분 갱신은 옛 id를 유지하고 새 카드에 `max(id)+1`부터 줍니다(`incremental.py:154-172, 357-362`). 전체 재구축만 번호를 다시 매깁니다. 이벤트도 덱도 가리키지 않는 카드 행은 지웁니다.
- 판정: confirmed. contract_edit_to_match_code. 동결 차단 아님. id는 버리는 캐시 안의 값입니다. 파일, digest, 정렬에 들어가지 않습니다.
- 참고: 구현은 한 번의 갱신 안에서 새 카드를 정렬 순서로 번호 매기지만 계약은 그 순서를 정하지 않아 더 느슨합니다. 모순은 아닙니다. 시험은 `test_card_ids_after_a_full_rebuild_are_ranks_in_sorted_card_keys`(`test_cache_rebuild.py:145`) 등 4개입니다.
- old_text:

> 2. 캐시의 정수 card id는 전체 재구축 때 `sorted(card_key)`의 순번으로 붙입니다. 정렬, 무작위 큐, fuzz seed에 이 정수를 쓰지 않습니다(M2).

- new_text:

> 2. 캐시의 정수 card id는 전체 재구축 때 `sorted(card_key)` 순서의 1부터 시작하는 순번입니다. 카드 집합은 이벤트가 닿은 카드와 덱 체크아웃의 카드를 합친 것입니다. 증분 갱신은 옛 id를 유지하고 새 카드에 `max(id)+1`부터 줍니다. 한 번의 갱신 안에서 새 카드끼리의 순서는 정하지 않습니다. 전체 재구축이 번호를 다시 매깁니다. id는 그 캐시 안에서만 뜻이 있습니다. 파일, digest, 서버 메시지에 넣지 않습니다. 정렬, 무작위 큐, fuzz seed에 이 정수를 쓰지 않습니다(M2).

- 코드 영향: 없음.
- 신뢰도: high

### 5.8 G08 동기화 절차와 장치 fork (9.4-9.6)

#### CI-17 서버 파일 방향과 서버가 더 긴 경우

- 문제: 구현자는 과제문의 방향(내 파일이 서버 파일의 prefix)이 아니라 계약의 방향(서버 파일이 내 파일의 prefix)을 구현했습니다. 계약은 이미 이 방향입니다(9.4 4단계, 9.6 감지, V06). 다만 서버 파일이 내 파일보다 긴 경우(백업 복원)와 서버 파일이 LF로 끝나지 않는 경우를 말하지 않습니다. 코드는 두 경우를 DIVERGED로 판정합니다(`eventlog.py` `compare_with_server`, `compare_with_server_digest`, `plan_upload`). 시험은 `test_T13_restored_backup_where_the_server_is_ahead_is_a_fork`, `test_T13_a_server_file_that_does_not_end_with_lf_is_not_a_base`, `test_T13_digest_comparison_matches_the_byte_comparison`입니다.
- 판정: revised. editorial_with_code_fix. 동결 차단 아님. 파일 형식과 거부 코드가 바뀌지 않습니다.
- 검증 수정: 제안의 "코드 영향 없음"이 틀렸습니다. 서버 파일이 LF로 끝나지 않으면 `plan_upload`와 `compare_with_server`는 DIVERGED인데 `resolve_device_fork`는 fork가 아니라고 봅니다(실행 확인: `compare: DIVERGED`, `plan_upload: diverged=('2026-12.jsonl',)`, `resolve forked: False`). `resolve_device_fork`가 `server_files`를 비교 전에 `truncate_to_last_lf`로 자르기 때문입니다. 감지가 fork라 하고 처리가 아무것도 안 하면 매 동기화마다 같은 fork가 반복됩니다. "서버가 더 긴 경우에는 미전송 줄이 없다"는 내 파일이 서버 파일의 prefix일 때만 참이므로 "내 줄이 모두 서버에 있으면"으로 고쳤습니다. V06은 서버 기준 파일이 LF로 끝난다고 정하므로 LF 없는 서버 파일은 서버 손상의 경우뿐입니다. 시험은 `compare_with_server`만 확인하고 `resolve_device_fork`를 확인하지 않습니다.
- old_text:

> 감지는 9.4절 4단계의 prefix 비교입니다. 서버 파일이 내 파일의 prefix가 아니면 갈림입니다.

- new_text:

> 감지는 9.4절 4단계의 prefix 비교입니다. 서버 파일이 내 파일의 prefix가 아니면 갈림입니다. 서버 파일이 내 파일보다 길어도 갈림입니다. 백업 복원이 이 경우입니다. 그대로 이어 쓰면 서버에 있는 `seq`를 다시 쓰기 때문입니다. 서버 파일이 LF로 끝나지 않아도 갈림입니다. 내 파일의 마지막 LF 뒤 조각은 비교에서 뺍니다. 내 줄이 모두 서버에 있으면 미전송 줄은 0개입니다. 그래도 갈림 파일이 하나라도 있으면 새 장치 id를 만들고 옛 파일을 서버 내용으로 바꿉니다.

- 코드 영향: `store/eventlog.py`의 `resolve_device_fork`가 `server_files`를 자르기 전에 `compare_with_server`로 판정하게 고칩니다(권장). 아니면 LF 문장을 계약에서 뺍니다. LF로 끝나지 않는 서버 파일에서 `forked`가 True인지 확인하는 시험을 `test_eventlog.py`에 더합니다.
- 신뢰도: high

#### CI-18 fork 처리 3-6단계와 undo (소유자 결정)

- 문제: 구현자의 보고("9.6 3-6단계는 감지만 구현했습니다")는 지금 코드와 맞지 않습니다. `store/eventlog.py`의 `resolve_device_fork`가 3-6단계를 구현하고 `test_T13_*`가 확인합니다. 그러나 계약 문구와 세 군데에서 다릅니다. (1) 4단계는 "옮기지 않은 줄을 가리키는 undo는 대상 줄도 함께 옮깁니다"라고 씁니다. 구현은 이미 전송한 rev나 ovr 줄을 새 장치로 복사합니다. 그리고 undo가 복사본을 가리키게 합니다. 복사본은 옛 장치의 원본 줄을 취소하지 못합니다. 실행 확인에서 복구 뒤 digest가 서버만 있는 상태와 같았습니다. 사용자의 undo가 조용히 사라집니다. 6.6 규칙 3은 undo 대상을 같은 장치로 제한하고 `td`는 import 장치만 허용하므로 계약 안에서 이 undo를 보존할 수 없습니다. (2) 대상이 rev나 ovr가 아닌 미전송 undo는 버립니다. 계약에 없습니다. (3) 서버에 없는 옛 장치 파일은 삭제하고, writer 잠금을 함수가 직접 쥐므로 9.4 1단계에서 잠금을 쥔 writer를 먼저 닫아야 합니다. 계약에 없습니다. "미검증" 표시도 T13 시험이 생겼으므로 갱신합니다.
- 판정: revised. owner_decision_needed. 동결 차단. (1)은 이벤트 스키마와 V09에 영향이 있어 소유자가 고릅니다. 선택지 A, B, C는 8절에 있습니다. 신뢰도 medium.
- 검증 수정: 갈림 파일이 하나라도 있으면 모든 월 파일의 미전송 줄(LOCAL_AHEAD 파일의 꼬리 포함)을 새 장치로 옮기고 모든 옛 파일을 서버 상태로 되돌립니다. 3단계 문구에 이를 넣었습니다. 선택지 C의 빈틈입니다. 서버에 이미 같은 대상의 undo가 있으면 옮긴 `td` undo가 6.6 규칙 4를 어깁니다. `_check_undo`는 장치 간 중복을 보지 않습니다. 그래서 갈림 처리가 그 undo를 버리게 정해야 합니다. "중단되어도 줄을 잃지 않는다"는 시험이 없으므로 "설계 의도"로 적었습니다. 새 장치 id의 저장 위치가 계약에 없습니다. sync-state.json은 버릴 수 있으므로 그 안에 두면 안 됩니다. 4.2 또는 9.1 묶음이 정합니다. 계약 0.1절의 "사용자 선택 대기" 표에 이 항목의 행을 더해야 합니다.
- old_text:

> 3. 새 장치 id를 만듭니다. 미전송 줄을 새 장치 폴더로 옮깁니다. `seq`를 1부터 다시 매깁니다. `ts`는 그대로입니다.
> 4. 옮긴 줄 안의 `undo.tgt`와 `pe`는 새 `seq`로 고칩니다. 옮기지 않은 줄을 가리키는 `undo`는 대상 줄도 함께 옮깁니다.
> 5. 옛 장치 파일은 서버 상태와 같은 내용으로 되돌립니다. 서버의 줄은 다른 설치가 쓴 것입니다.
> 6. 이후 새 장치 id로 계속 씁니다.
>
> 이 절차는 제안입니다. 시험하지 않았습니다. 미검증입니다(F7, K7).

- new_text:

> 3. 새 장치 id를 만듭니다. 갈림 파일이 하나라도 있으면 모든 월 파일의 미전송 줄을 새 장치 폴더로 옮깁니다. `seq`를 1부터 다시 매깁니다. `ts`는 그대로입니다. 새 줄은 `ts`로 월 파일을 고릅니다.
> 4. 옮긴 줄 안의 `undo.tgt`와 `pe`는 새 `seq`로 고칩니다. 이미 전송한 줄을 가리키는 `pe`는 그대로 둡니다. 대상이 `rev`나 `ovr`가 아닌 미전송 `undo`는 효과가 없으므로 버립니다. 이미 전송한 `rev`나 `ovr`를 취소하는 미전송 `undo`는 옛 장치 줄을 `td`로 가리킵니다. 서버에 이미 같은 대상의 `undo`가 있으면 그 `undo`는 버립니다. 사용자 선택 대기: 갈림 때의 undo 처리(선택지 C 기준).
> 5. 새 줄을 쓴 뒤에 옛 장치 파일을 서버 파일과 같은 바이트로 되돌립니다. 서버에 없는 옛 파일은 지웁니다. 서버의 줄은 다른 설치가 쓴 것입니다. 되돌리기는 임시 파일, flush, rename 순서입니다.
> 6. 이후 새 장치 id로 계속 씁니다. 옛 장치 id에는 다시 쓰지 않습니다. 앱은 새 장치 id를 기억합니다. 저장 위치는 4.2절 묶음이 정합니다.
>
> 갈림 처리는 writer를 닫은 뒤 잠금을 새로 쥐고 합니다. 새 줄을 먼저 디스크에 쓰므로 중단되어도 줄을 잃지 않는 것이 설계 의도입니다. 같은 새 장치 id로 다시 실행하면 빠진 부분만 채웁니다. 갈림 감지는 9.4절 4단계, 처리는 이 절입니다. 단위 시험(T13)은 있으나 두 설치의 실제 동기화 시험과 중단 시험은 없습니다. 이 절차의 끝에서 끝까지 동작은 미검증입니다(F7, K7).

- 코드 영향: `eventlog.py`의 `resolve_device_fork`, `_remap_event`(선택지에 따라 복사 로직 변경). 선택지 C이면 `events.py`의 undo `td` 검증, `fold.py`의 취소 계획이 비 import 장치의 `td`를 받는지 확인, 서버 검증기, `td` undo 시험을 바꿉니다. `test_eventlog.py`의 `test_T13_undo_and_pe_follow_the_new_seq_and_an_undo_of_a_sent_line_takes_a_copy`, `test_T13_an_unsent_undo_of_a_line_that_cannot_be_undone_is_dropped`, `test_T13_a_resolved_fork_folds_like_the_server_plus_the_original_unsent_lines`는 참조 상태가 같은 결함을 공유하므로 undo가 사라지는 경우를 잡도록 고칩니다.
- 신뢰도: medium

#### CI-66 9.4 로컬 단계의 소유 위치

- 문제: 9.4 로컬 단계(1, 4, 5, 7, 8)의 소유 파일이 계약에 없습니다. 구현자 c1은 4-6단계를 `rebuild.py`의 `plan_upload`로, 8단계를 `receive_remote_file`로 구현했습니다(`rebuild.py:470, 503`). 1단계는 `EventLogWriter`, fork 처리는 `resolve_device_fork`입니다. 7단계의 `sync-state.json`은 어느 모듈도 읽거나 쓰지 않습니다(`sync_state_path` 속성과 주석뿐). `plan_upload`는 서버에만 있는 내 장치 파일(크기 0 초과)도 fork로 보고하는데 계약에 없습니다.
- 판정: revised. contract_edit_to_match_code. 동결 차단 아님. 로컬 파일 동작과 문구뿐입니다. 신뢰도 medium.
- 검증 수정: 계약 본문에 `rebuild.py`, `plan_upload` 같은 코드 이름을 넣지 않습니다. 계약은 src 경로나 함수 이름을 어디서도 쓰지 않습니다(grep 0건). 소유 위치는 코드 docstring이나 18절 구현 상태에 둡니다. 계약 본문에 구현 상태("7단계는 아직 구현이 없다")를 섞지 않습니다. 봉인 오프셋 복구 불가 주장은 정확하지 않습니다. 10.3절 끄기 4단계에서 봉인 오프셋은 서버 확인 오프셋 이후의 시작점입니다. 끄는 동안 서버는 `events/**` 쓰기를 거부합니다(V13). 그래서 그 값은 봉인한 옛 장치 id의 서버 파일 크기와 같습니다. 복구할 수 없는 것은 어느 장치 id가 봉인되었는지입니다. 추측입니다: 근거는 10.3절 3-4단계와 V13이며 시험하지 않았습니다. 9.1절 1151줄의 "버려도 서버 상태에서 복구"를 같은 편집에서 "확인 오프셋은 버려도 서버 상태에서 복구합니다. 봉인한 장치 id의 목록은 로컬에만 있습니다"로 고칩니다. 10절 묶음과 같은 문구로 맞춥니다.
- old_text:

> 7. 서버가 수락하면 `sync-state.json`의 오프셋을 갱신합니다.
> 8. 서버에 있고 내게 없는 다른 장치의 줄을 받아 캐시를 갱신합니다.

- new_text:

> 7. 서버가 수락하면 `sync-state.json`의 오프셋을 갱신합니다. 쓸 때는 임시 파일, fsync, rename 순서를 지킵니다.
> 8. 서버에 있고 내게 없는 다른 장치의 줄을 받아 캐시를 갱신합니다. 받은 파일은 서버 바이트로 통째로 바꿉니다. 마지막 LF 뒤 조각은 버립니다.
>
> 내 장치 파일이 서버에만 있으면 그것도 갈림입니다. 추측입니다: 봉인한 장치 id의 확인 오프셋은 서버 파일 크기와 같아 서버에서 복구할 수 있습니다. 어느 id가 봉인되었는지는 로컬에만 있습니다. 그 기록을 잃으면 봉인한 줄이 다시 올라갈 수 있습니다.

- 코드 영향: 신규 `src/sunreeview/store/syncstate.py`(`sync-state.json` 읽기와 쓰기, 확인 오프셋과 봉인 오프셋, 원자적 쓰기)를 추가합니다. `LocalLayout.sync_state_path` 사용처를 연결합니다. sync-state 왕복, 파일 손상과 부재 때 복구, 봉인 오프셋 보존 시험을 더합니다. `rebuild.py`와 `test_cache_rebuild.py`는 바꾸지 않습니다.
- 신뢰도: medium

### 5.9 G09 프로필, 동의, 동기화 상태와 서버 검증 (5.3, 10.2, 11.2)

#### CI-41 V11의 rev 거부 코드

- 문제: 5.3절 쓰기 규칙 3은 `rev`가 크지 않으면 `E_STALE`이라고 합니다. V11은 `rev` 증가를 `E_SCHEMA` 한 코드로 묶습니다. 구현은 `rev`가 크지 않으면 `E_STALE`(409, "다시 조회")이고 나머지 V11 검사(`github_id`, 스키마, epoch)는 `E_SCHEMA`(422)입니다. 검사 순서는 `github_id`, `rev`, `epoch`입니다. 같은 `rev`로 바이트가 같은 파일을 다시 보내도 `E_STALE`입니다(`store/profile.py:391-423`).
- 판정: confirmed. contract_edit_to_match_code. 동결 차단. 거부 코드와 검사 순서를 정합니다. 5.3절 규칙 3은 이미 맞아서 고치지 않습니다.
- 검증 참고: 실행 확인했습니다. 같은 profile 재제출은 `E_STALE`, `github_id` 불일치와 rev 0을 함께 주면 `E_SCHEMA`, rev가 같고 epoch가 5이면 `E_STALE`입니다. 시험 인용을 `test_first_write_checks_folder_and_epoch`가 아니라 `test_rev_must_be_greater_than_the_stored_rev`(`test_profile.py:479-487`)로 바로잡습니다. 11.3절 E_STALE 행("서버 상태가 앞서 나갔습니다")은 profile rev 거부를 포함하지 않으므로 11.3 묶음이 보강합니다.
- old_text:

> | V11 | `profile.json`이 스키마를 통과합니다. `github_id` 일치, `rev` 증가, `sync.epoch`는 같거나 끈 뒤 켤 때만 +1입니다. | `E_SCHEMA` | 5.3절 |

- new_text:

> | V11 | `profile.json`이 스키마를 통과하고 `github_id`가 폴더 id와 같습니다. `rev`는 저장된 값보다 커야 합니다. `sync.epoch`는 5.3절 규칙을 지킵니다. 검사 순서는 `github_id`, `rev`, `sync.epoch`입니다. | `E_SCHEMA`. `rev`가 크지 않으면 `E_STALE` | 5.3절 |

- 코드 영향: 없음.
- 신뢰도: high

#### CI-42 sync.epoch 증가 규칙 (소유자 결정)

- 문제: V11은 epoch가 "같거나 끈 뒤 켤 때만 +1"이라 합니다. 서버는 오프라인에서 일어난 끄기와 켜기를 보지 못합니다(10.3절 한계). 구현은 epoch가 같거나, 새 `sync.enabled`가 true일 때 +1만 받습니다(`store/profile.py:417-423`). 저장값이 켜짐/1인데 로컬이 끄기, 켜기, 끄기를 거치면 새 값은 꺼짐/2이고 서버가 `E_SCHEMA`로 거부합니다. 앱이 막힙니다. 추측입니다: 드문 경우입니다. 근거는 `test_epoch_rules`의 jump, odd 사례입니다.
- 판정: revised. owner_decision_needed. 동결 차단. 서버가 `profile.json`을 받아들이는 조건입니다. 신뢰도 medium. 선택지는 8절에 있습니다. 추천은 B입니다.
- 검증 수정: 안 B에도 빈틈이 있습니다. 오프라인 동의 뒤 끄기와 켜기를 하고 처음 올리면 epoch가 2라서 첫 제출 규칙("1이어야 한다")이 같은 막힘을 만듭니다. 코드의 epoch 상한은 2^53-1입니다(`profile.py:136`). 큰 값을 올리면 학습자 프로필이 더는 켜지 못합니다. 해는 학습자 본인에게만 갑니다. 상한(저장값+32)을 두는 변형을 소유자가 검토합니다. 상한 값은 추측입니다. 새 문구는 앱이 다시 켤 때 1 올린다는 쓰는 쪽 규칙을 남깁니다(10.3절 켜기 1항, T25). "저장된 값이 꺼짐"은 `sync.enabled`를 가리킨다고 적습니다.
- old_text:

> | `sync.epoch` | int | 1부터 시작합니다. 끈 뒤 다시 켤 때만 1 오릅니다. |

- new_text (안 B 기준):

> | `sync.epoch` | int | 앱은 다시 켤 때 1 올립니다. 서버는 저장된 값보다 줄어든 값을 거부합니다. 저장된 `sync.enabled`가 false이고 새 값이 true이면 epoch는 저장된 값보다 커야 합니다. 서버는 오프라인 끄기와 켜기를 볼 수 없으므로 그 밖의 증가도 받습니다. 첫 제출은 1입니다. |

- 코드 영향: 안 A는 코드 변경이 없고 V11 문구만 정합니다. 안 B는 `store/profile.py` `check_write`의 step 검사(417-423줄)를 "step < 0 거부, 꺼짐에서 켜짐은 step >= 1"로 바꿉니다. 그리고 `test_epoch_rules`의 jump, odd, 켜짐/1에서 꺼짐/2 사례를 고칩니다. 10.3절 "다른 장치가 epoch가 로컬보다 큰 것을 보면 봉인한다"는 안 B에서도 유지됩니다. 9.6절 묶음은 epoch가 1씩만 오른다고 가정하면 안 됩니다.
- 신뢰도: medium

#### CI-43 V13의 검사와 순서

- 문제: V13은 `consent.version`과 `sync.enabled`만 말합니다. 구현은 `consent.items`가 아홉 항목을 모두 담는지도 검사하고 `E_CONSENT`를 냅니다. 여러 조건이 겹칠 때의 순서도 계약에 없습니다. 구현은 sync 꺼짐을 먼저 검사합니다(`profile.py:427-444`).
- 판정: confirmed. contract_edit_to_match_code. 동결 차단. 거부 코드와 HTTP 상태(426 대 403)를 정합니다.
- 검증 참고: 실행 확인했습니다. sync 꺼짐과 낮은 `min_consent`가 겹치면 `E_SYNC_OFF`, 꺼짐이고 items가 빈 목록이며 버전도 낮아도 `E_SYNC_OFF`입니다. 10.7절 1475줄의 "아니면 E_CONSENT"는 K3(sync 켜짐)만 다루므로 충돌하지 않습니다. "서버의 profile 또는 같은 제출의 profile" 중 둘이 다르면 어느 쪽을 쓰는지는 계약에 없습니다. 추측입니다: 같은 제출의 profile이 우선일 가능성이 큽니다. 별도 항목으로 남깁니다. 순서를 고정하는 시험이 없습니다.
- old_text:

> 새 이벤트는 서버의 `profile`(또는 같은 제출의 `profile`)이 `consent.version >= min_consent`이고 `sync.enabled`가 true일 때만 받습니다. 새 학습자의 첫 제출에는 동의가 담긴 `profile.json`이 있어야 합니다.

- new_text:

> 새 이벤트는 서버의 `profile`(또는 같은 제출의 `profile`)이 아래 네 검사를 차례로 통과할 때만 받습니다. 첫째, `profile`이 없으면 `E_CONSENT`입니다. 둘째, `sync.enabled`가 false이면 `E_SYNC_OFF`입니다. 셋째, `consent.version`이 `min_consent`보다 낮으면 `E_CONSENT`입니다. 넷째, `consent.items`가 아홉 항목을 모두 담지 않으면 `E_CONSENT`입니다. 새 학습자의 첫 제출에는 동의가 담긴 `profile.json`이 있어야 합니다.

- 코드 영향: 없음. `test_profile.py`에 순서 시험을 더합니다. 꺼짐과 낮은 버전이 겹치면 `E_SYNC_OFF`, 꺼짐이 아니고 버전과 items가 모두 틀리면 `E_CONSENT`인 사례입니다.
- 신뢰도: high

#### CI-44 K4의 profile.json과 K3에서의 삭제 요청

- 문제: 10.2절은 K4(삭제 요청됨)에서 `profile.json`에 무엇이 있는지 말하지 않습니다. K3에서 K4로 가는 전이도 표에 없습니다(T7은 K1, T8은 K2에서만). 구현은 T7에서 sync를 끄고 `rev`를 올립니다(epoch 그대로). T8은 아무것도 쓰지 않습니다. K3에서의 삭제 요청은 `TransitionError`입니다. K4와 K5는 파일에 저장하지 않습니다(`store/profile.py:655-667`).
- 판정: confirmed. contract_edit_to_match_code. 동결 차단 아님. 쓰는 파일은 이미 허용된 sync 꺼짐 파일입니다. 신뢰도 medium.
- 검증 참고: 추측입니다: 소유자가 한 번 확인하면 안전합니다. K1에서 T7이 sync를 끄는 선택은 서버의 이벤트 수락 범위를 바꿉니다. T7에서 sync를 끄는 일에 10.3절 끄기 4항(미전송 줄 봉인)이 따르는지 말하지 않습니다. `profile.py`에 봉인 코드가 없어 앱 구현자가 빠뜨릴 수 있습니다. 별도 항목으로 남깁니다. 10.5절 E2(roster를 erased로 표시)는 K5 판정 시점(T9 뒤)과 어긋날 수 있어 10.5 묶음이 확인합니다. 삭제 요청 기록을 앱이 어디에 두는지는 9.1절 로컬 레이아웃에 없습니다.
- old_text:

> ### 10.3 탈퇴 (동기화 끄기)

- new_text (이 제목 앞에 삽입):

> K4의 `profile.json`은 `sync.enabled`가 false인 파일입니다. T7은 `sync`를 `{enabled: false, epoch: E, at}`로 쓰고 `rev`를 올립니다. `epoch`는 그대로입니다. T8은 이미 꺼져 있으므로 파일을 쓰지 않습니다. T10 뒤는 K2이고 다시 켜려면 T3을 씁니다.
>
> K4와 K5는 `profile.json`에 저장하지 않습니다. K4는 삭제 요청 기록이 정합니다. K5는 roster의 `erased`가 정합니다.
>
> K3에서 삭제를 요청하려면 먼저 T6으로 K2에 갑니다. 그다음 T8을 합니다. 앱은 두 단계를 한 조작으로 묶을 수 있습니다. 전이는 12개 그대로입니다.
>
> ### 10.3 탈퇴 (동기화 끄기)

- 코드 영향: 없음. `test_profile.py`에 `turn_sync_off`(T6) 뒤 `request_erasure`(T8)가 K2 파일을 그대로 돌려주는 시험을 더합니다.
- 신뢰도: medium

#### CI-45 consent.items의 부분집합

- 문제: 5.3절은 `consent.items`를 "고정 어휘만 허용"이라 하고 부분집합 규칙이 없습니다. 구현은 쓰는 쪽(`grant_consent`, `reconsent`, `turn_sync_on`)에서 아홉 항목 전부를 요구합니다. 읽는 쪽(`Profile.from_dict`)은 어휘 안의 중복 없는 부분집합을 받아 어휘 표 순서로 정렬합니다. 옛 파일을 읽기 위해서입니다. 추측입니다: 어휘가 늘 때 옛 동의가 이 경로로 파싱됩니다. 근거는 `consent.version`이 `min_consent`로 오르는 10.7절입니다.
- 판정: confirmed. contract_edit_to_match_code. 동결 차단. 스키마 수락 조건과 파일 바이트(항목 순서)를 정합니다.
- 검증 참고: 실행 확인했습니다. 중복, 알 수 없는 항목, 비문자열은 `E_SCHEMA`이고 빈 목록은 받습니다. 서버가 받은 바이트의 항목 순서는 정규형이 아닐 수 있고 5.3절 쓰기 규칙 2의 sha256 동점 규칙에 영향을 줍니다. 서버가 받은 바이트가 정규형이라는 요구가 계약에 없어 직렬화 형식 묶음과 맞춥니다. 시험 인용은 `test_consent_items_in_any_order_are_normalised_to_vocabulary_order`(약 207줄)와 `test_T28`의 partial 사례입니다. 빈 목록 파싱 시험은 없습니다.
- old_text:

> | `consent.items` | list | 고정 어휘만 허용합니다. 아래 표입니다. |

- new_text:

> | `consent.items` | list | 아래 표의 어휘만 허용합니다. 중복은 `E_SCHEMA`입니다. 읽는 쪽은 어휘 안의 부분집합도 받고 표 순서로 맞춥니다. 쓰는 앱은 아홉 항목을 모두 표 순서로 씁니다. 이벤트는 아홉 항목이 모두 있을 때만 받습니다(V13). |

- 코드 영향: 없음. 빈 목록 `[]` 파싱 시험을 더하면 좋습니다.
- 신뢰도: high

### 5.10 G10 course.json, roster.yml 문법과 파서 엄격도 (5.1-5.2)

CI-47과 CI-48은 서로 가리킵니다. CI-46, CI-47, CI-48을 같은 변경에 넣습니다.

#### CI-46 course.json 값 규칙

- 문제: 5.1은 course.json의 값 어휘를 정하지 않았습니다. `course_id`, `relay_url`, `deck_repos[].url`, `visibility`, `ref`, `history_purge`의 형식과 `limits`의 필수 키, 숫자 범위가 없습니다. 구현은 `store/contentrepo.py:911-1155`에서 정했습니다. `course_id`는 `[a-z2-7]{12}`이고 URL은 https만 허용합니다. `visibility`는 public과 private, `ref`는 `[A-Za-z0-9._/-]{1,200}`이며 `..`, 맨 앞 `/`, 맨 앞 `-`를 거부합니다. 숫자는 1..2^53-1이고 `limits` 9개 키는 모두 필수입니다. `transport`가 unset이면 `relay_url`과 `records_repo`가 모두 null입니다. 시험은 `test_contentrepo.py:831, 885, 912`입니다.
- 판정: revised. contract_edit_to_match_code. 동결 차단. 동결 뒤 바꾸면 `format_version`을 올려야 합니다(14.2). 11.3 표에는 `ts_future_ms` 행과 키 이름이 없어 대응표도 필요합니다. 추측입니다: git ref 이름 규칙 전체는 구현하지 않아 `//`나 `.lock`이 든 ref는 통과합니다. fetch 단계가 거부하는지는 확인하지 못했습니다.
- 검증 수정: url 행의 "사용자 이름, 비밀번호 거부"가 코드와 다릅니다. `_https_url`은 `parts.username`과 `parts.password`의 참 거짓으로 거릅니다. 실행 확인: `https://@github.com/x`와 `https://:@github.com/x`가 통과합니다. "비어 있지 않은 사용자 이름이나 비밀번호"로 고쳤습니다. 코드를 조이려면 별도 변경으로 `_https_url`이 `@`를 거부하게 합니다. E_FORMAT과 E_SCHEMA는 파서의 오류 분류이고 제출 거부 코드는 11.3절이 정한다는 문장을 더했습니다. "하나라도 어기면 파일 전체를 거부한다"는 CI-47의 관대 읽기와 겉으로 충돌하므로 "알 수 없는 키만 14.2절을 따른다"를 첫 문단에 넣었습니다. `history_purge`는 결정 11(18.1절)에 묶여 있어 패턴만 고정하고 값 목록은 열어 둡니다. 4.2 id 표에 `course_id` 행이 없는 것은 모순이 아니라 빈칸입니다. 4.2 묶음이 `course_id`를 추가하고 생성 방법(`os.urandom(8)`의 앞 60비트)을 정할 수 있습니다. 현재 `course_id`를 만드는 코드는 없습니다.
- old_text:

> | `retention` | 객체 | 결정 11 전까지 비워 둡니다. |

- new_text:

> | `retention` | 객체 | 결정 11 전까지 비워 둡니다. 키는 `erasure_sla_days`와 `history_purge`입니다. |
>
> 값 규칙입니다. 검증기와 앱은 아래 규칙으로 `course.json`을 읽고, 하나라도 어기면 파일 전체를 거부합니다. 알 수 없는 키만 14.2절을 따릅니다.
> `format_version`이 다르면 `E_FORMAT`이고, 나머지 위반은 `E_SCHEMA`입니다. 이 코드는 파서의 오류 분류입니다. 제출 거부 코드는 11.3절이 정합니다.
> 파일은 BOM 없는 UTF-8입니다. 중복 키와 NaN은 거부합니다.
>
> | 필드 | 규칙 |
> |---|---|
> | `course_id` | `^[a-z2-7]{12}$`입니다. 4.2절의 deck_id와 같은 형식입니다. |
> | `title` | 비어 있지 않은 문자열입니다. |
> | `relay_url` | `transport`가 `relay`이면 필수인 https URL입니다. 그 밖에는 null입니다. |
> | `records_repo` | `transport`가 `pr`이면 필수입니다. `^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$`이고 `..`가 없습니다. 그 밖에는 null입니다. |
> | `deck_repos` | 객체 목록입니다. 빈 목록도 허용합니다. 객체마다 `url`, `visibility`, `ref`가 모두 필요합니다. |
> | `deck_repos[].url` | https URL입니다. 호스트가 있어야 합니다. 비어 있지 않은 사용자 이름이나 비밀번호, 공백, 제어 문자는 거부합니다. 경로와 query는 검사하지 않습니다. |
> | `deck_repos[].visibility` | `public` 또는 `private`입니다. 3.1절의 덱 저장소 가시성과 같습니다. |
> | `deck_repos[].ref` | `^[A-Za-z0-9._/-]{1,200}$`입니다. `..`를 포함하거나 `/` 또는 `-`로 시작하면 거부합니다. |
> | `min_app` | `^[0-9]+\.[0-9]+\.[0-9]+$`입니다. |
> | `v_max`, `stale_days`, `merge_interval_s` | 양의 정수입니다. |
> | `limits` | 아래 9개 키가 모두 필수인 객체입니다. 값은 양의 정수입니다. |
> | `retention.erasure_sla_days` | null 또는 양의 정수입니다. |
> | `retention.history_purge` | `^[a-z_]{1,32}$`입니다. 지금 정의한 값은 `undecided`뿐입니다. 나머지 값은 결정 11이 정합니다. |
>
> - 양의 정수는 1 이상 2^53-1 이하입니다. 불리언과 문자열은 받지 않습니다.
> - `transport`가 `unset`이면 `relay_url`과 `records_repo`가 모두 null입니다.
> - `relay`이면 `records_repo`가 null이고, `pr`이면 `relay_url`이 null입니다.
> - 알 수 없는 키는 14.2절을 따릅니다.
> - git ref 이름 규칙 전체는 검사하지 않습니다. `//`, 끝의 `/`, `.lock`이 그 예입니다. 미검증입니다: fetch가 이를 거부하는지 확인하지 못했습니다.
> - `pr`에서 `private` 덱은 3.2절이 지원하지 않습니다. 이 조합은 검사하지 않습니다.
>
> `limits` 키와 11.3절 한도의 대응입니다.
>
> | 키 | 11.3절 한도 |
> |---|---|
> | `line_bytes` | 줄 |
> | `part_bytes` | 이벤트 part 파일 |
> | `profile_bytes` | `profile.json` |
> | `devices` | 학습자당 장치 수 |
> | `submit_lines`, `submit_bytes` | 한 번의 제출 |
> | `learner_bytes` | 학습자 폴더 총량 |
> | `pending_bytes` | 승인 대기 학습자의 브랜치 |
> | `ts_future_ms` | V08의 `ts` 상한입니다. 수신 시각에 더하는 값이고 기본값은 600,000입니다. |

- 코드 영향: 없음. 11.3 묶음은 같은 키 이름을 쓰고 V08의 "수신 + 10분"을 `ts_future_ms` 기본값 600,000과 맞춥니다. 3.1과 3.2 묶음이 `transport=pr`과 `private`의 조합을 금지하려면 `Course.from_dict`도 고쳐야 합니다.
- 신뢰도: high

#### CI-47 14.2의 엄격 모드와 관대 모드

- 문제: 14.2는 옛 앱이 모르는 필드를 무시한다고 쓰고, V05와 C-11은 알 수 없는 키를 거부한다고 씁니다. 읽는 쪽이 다르다는 설명이 없어 충돌처럼 보입니다. 구현은 한 파서에서 `strict` 인자로 나눕니다. `events.parse_line`, `Profile.from_dict`, `Course.from_dict`, `Note.from_dict`는 `strict=True`가 기본값입니다. `strict=False`는 알 수 없는 키를 버리고 알 수 없는 `ovr` op와 `cfg` 키를 `UnknownEvent`로 건너뜁니다. Roster는 관대 모드가 없습니다. 시험은 `test_events.py:1206`, `test_profile.py:202`, `test_contentrepo.py:890`입니다.
- 판정: revised. contract_edit_to_match_code. 동결 차단. 14.2는 동결 뒤 변경을 작은 변경으로 볼지 정하는 규칙 자체입니다. 경계 사례입니다.
- 검증 수정: "기본값은 엄격입니다"는 파서에만 맞습니다. `eventlog.recover_state`는 `strict` 기본값이 False입니다(`eventlog.py:409`). 문구를 "파서의 기본값"으로 한정했습니다. 관대 행의 `k` 건너뛰기는 알려진 `v`의 줄에서만 맞습니다. 새 `v`는 `E_FORMAT`입니다. V11은 알 수 없는 키 거부를 글자로 적지 않으므로 V11 담당 묶음과 맞춥니다.
- old_text:

> 검증기는 줄 단위로 `v`를 확인합니다. 알 수 없는 키는 거부하므로(V05) 작은 변경은 반드시 검증기를 먼저 배포합니다.

- new_text:

> 알 수 없는 키를 다루는 방식은 읽는 쪽에 따라 둘입니다. 같은 파서가 `strict` 인자로 둘을 지원합니다.
>
> | 모드 | 읽는 쪽 | 알 수 없는 키 |
> |---|---|---|
> | 엄격(`strict=True`, 파서의 기본값) | 검증기와 `verify` | 거부합니다(`E_SCHEMA`). V05와 V11이 이 모드입니다. |
> | 관대(`strict=False`) | 앱 | 무시하고 버립니다. 알려진 `v`의 줄에서 알 수 없는 `ovr` op, `cfg` 키, `k`는 건너뛰고 개수를 보고합니다. |
>
> - 두 모드에서 같은 것입니다. 필수 키 누락, 타입, 열거값, 정규식, `E_FORMAT` 검사입니다.
> - 새 `v`나 새 `format_version`은 관대 모드에서도 `E_FORMAT`입니다.
> - 이 구분은 이벤트 줄, `profile.json`, `course.json`, 노트 JSON에 적용합니다.
> - `roster.yml`에는 관대 모드가 없습니다. 모르는 키는 항상 오류입니다(5.2절).
> - 앱의 읽기 경로는 관대 모드를 명시해서 고릅니다. 검증기 쪽 읽기는 기본값을 씁니다.
> - 관대 모드로 읽은 `profile.json`을 앱이 다시 쓰면 알 수 없는 키가 사라집니다.
> - 이벤트 줄은 추가만 하므로 원문이 남습니다.
>
> 알 수 없는 키는 엄격 모드가 거부하므로(V05) 작은 변경은 반드시 검증기를 먼저 배포합니다.

- 코드 영향: 없음. 현재 `src`에서 `strict=False`를 쓰는 곳은 `store/lines.py`와 `eventlog.py:1007`뿐입니다. 앱이 `profile.json`과 `course.json`을 읽는 코드가 생길 때 `strict=False`를 명시합니다.
- 신뢰도: high

#### CI-48 roster.yml 문법 부분집합

- 문제: 5.2는 `roster.yml` 예시만 있고 YAML 문법 범위를 정하지 않았습니다. 구현 `Roster.loads`(`contentrepo.py:1157-1375`)는 stdlib만 쓰는 작은 파서이고 부분집합만 받습니다. 허용은 주석, 빈 줄, 최상위 `format_version: 1`과 `learners`, 항목 키 `github_id`, `enrolled`, `status`, `erased_at`입니다. 거부는 탭, CR, BOM, 따옴표, 앵커, 흐름 문법, 문서 구분자, 알 수 없는 키, 중복 키, 중복 `github_id`입니다. 실행 확인: `erased_at`은 active 항목에서도 읽히고, 끝 LF가 없어도 읽히며, 최상위 키 순서는 자유입니다. 시험은 `test_roster_outside_the_subset_is_rejected`(BAD_ROSTERS 29건) 등입니다. 실제 YAML 파서와 결과를 비교한 시험은 없습니다.
- 판정: revised. contract_edit_to_match_code. 동결 차단. 파서가 받는 범위가 fail-closed 거부 조건을 정합니다. 신뢰도 medium.
- 검증 수정: 새 문구가 빠뜨린 동작이 있습니다. `text.split('\n')`와 `str.strip()`을 쓰므로 U+00A0만 있는 줄은 빈 줄이고 값 끝의 U+00A0은 버려집니다(실행 확인). 이 동작은 미검증으로 적었습니다. 제안의 "키 순서 자유와 빈 `learners:`를 직접 확인하는 시험이 없다"는 부정확합니다. 두 시험이 있습니다. 없는 시험은 `erased_at`의 status 무관 허용과 끝 LF 없음입니다. 코드 없이 "검증기는 모든 제출을 거부한다"만 쓰면 11.3절에 해당 코드가 없습니다. 파서 분류(`format_version` 불일치는 `E_FORMAT`, 그 밖은 `E_SCHEMA`)와 제출 거부 코드는 11.3 몫이라고 적었습니다. 추측입니다: 운영자 파일 오류에 학습자 탓으로 보이는 `E_SCHEMA`는 피하는 편이 좋습니다. 10.5의 "운영자가 status를 active로 되돌립니다"는 이 항목과 충돌하지 않습니다. `Roster.with_status`는 `erased_at`을 지우지만 `Roster.loads`는 남아 있어도 받습니다.
- old_text:

> - 숫자 id가 불변이고 재사용되지 않는다는 보장은 문서에서 확인하지 못했습니다(VA-C34). 미검증입니다.

- new_text:

> - 숫자 id가 불변이고 재사용되지 않는다는 보장은 문서에서 확인하지 못했습니다(VA-C34). 미검증입니다.
>
> `roster.yml` 문법입니다. 허용하는 YAML은 아래 부분집합뿐입니다. 이 밖의 입력은 오류이고, 검증기는 모든 제출을 거부합니다(fail-closed).
> 파서 오류 분류는 `format_version` 불일치가 `E_FORMAT`이고 나머지가 `E_SCHEMA`입니다. 제출 거부 코드는 11.3절에 없습니다. 미검증입니다: 검증기 구현이 아직 없습니다.
>
> - 파일은 BOM 없는 UTF-8입니다. CR과 탭을 쓰지 않습니다. 끝의 LF는 선택입니다.
> - 주석은 `#`로 시작합니다. `#`는 줄 처음이나 공백 뒤에 씁니다. 빈 줄을 허용합니다.
> - 최상위 키는 `format_version`과 `learners`뿐이고 각각 한 번만 씁니다. 순서는 자유입니다.
> - `format_version: 1`입니다. 다른 값은 `E_FORMAT`입니다.
> - `learners`는 `[]`이거나, 콜론 뒤에 블록 목록을 씁니다. 목록이 비어도 됩니다.
> - 항목은 `- `로 시작하고 대시 뒤 공백은 하나입니다. 모든 대시의 들여쓰기가 같아야 합니다.
> - 항목의 나머지 키는 대시보다 2칸 깊게 씁니다. 들여쓰기는 공백만 씁니다.
> - 항목 키는 `github_id`, `enrolled`, `status`, `erased_at`뿐입니다. 순서는 자유이고 중복은 오류입니다.
> - 값은 따옴표 없는 한 줄 스칼라입니다. 따옴표, 앵커, 태그, 흐름 문법, 여러 줄 스칼라는 값 검사에서 걸러집니다.
> - `github_id`는 4.2절의 정규식을 따릅니다. 같은 id를 두 번 쓰면 오류입니다.
> - `enrolled`와 `erased_at`은 달력에 있는 `YYYY-MM-DD`입니다. 둘의 선후는 검사하지 않습니다.
> - `status`는 소문자 `active`, `paused`, `erased` 중 하나입니다.
> - `enrolled`와 `status`는 필수입니다. `erased_at`은 선택이고 어떤 `status`에서도 허용합니다. 판정은 `status`만 봅니다.
> - 문서 구분자(`---`), 여러 문서, 앵커, 별칭, 태그는 쓰지 않습니다.
> - 알 수 없는 키는 항상 오류입니다. 관대 모드가 없습니다(14.2절).
> - 미검증입니다: U+00A0 같은 유니코드 공백만 있는 줄은 빈 줄로 읽고, 값 끝의 유니코드 공백은 버립니다.
>
> 도구가 파일을 다시 쓰면 주석이 사라집니다. 정식 형태는 `format_version`, `learners:`, 2칸 들여쓰기의 `- github_id` 순서입니다.
> 항목 키는 `github_id`, `enrolled`, `status`, `erased_at` 순서로 씁니다. 삭제 뒤 `active`로 되돌리면 도구가 `erased_at`을 지웁니다(10.5절).
> 다른 YAML 도구가 다시 쓴 파일은 거부될 수 있습니다. 미검증입니다: 실제 YAML 파서와 결과를 비교하지 않았습니다.

- 코드 영향: `contentrepo.py` 수정 불필요(`Roster.loads`, `_parse_roster`, `_roster_entry`가 이미 구현). 시험을 더합니다. active 항목의 `erased_at` 허용, `erased`인데 `erased_at`이 없는 항목, 끝 LF가 없는 파일, U+00A0 줄입니다.
- 신뢰도: medium

#### CI-54 모듈 위치 (계약 수정 없음)

- 문제: 구현자는 course.json(5.1), roster.yml(5.2), V01과 V03의 경로와 모드 검사를 `src/sunreeview/store/contentrepo.py`에 두었습니다. 계약은 모듈 위치를 어디에도 정하지 않습니다(grep 0건). 위치를 적은 곳은 `docs/design/anki-port-plan.md:79`이고 거기서 contentrepo는 "교사 트리 읽기/쓰기"로 설명됩니다. 충돌은 계약과 코드 사이가 아니라 계획 문서의 모듈 설명뿐입니다.
- 판정: revised(근거 보강). already_consistent. 동결 차단 아님. `data-contract.md`는 고치지 않습니다.
- 검증 수정: 후속 권고에 `docs/design/anki-port-plan-v2.md:233`도 넣습니다(이 파일은 작업 트리에서 수정 중입니다). 두 곳의 contentrepo 설명에 "기록 저장소 파일(course.json, roster.yml)과 V01, V03 검사 포함"을 더합니다. 요약 문서 `anki-port-plan-v2-summary.md:55`의 줄 수 1,418은 현재 1,447과 다르므로 고칩니다. 추측입니다: 검증기와 릴레이 코드를 쓸 때 `store/recordsrepo.py`로 나누는 편이 낫습니다. 지금 나누지 않아도 됩니다.
- old_text: 없음.
- new_text: 없음.
- 코드 영향: 없음.
- 신뢰도: high

## 6. 기각 목록

기각된 항목은 없습니다. 적대적 검증에서 verdict가 `refuted`인 항목이 0건입니다. 대신 검증이 제안의 일부를 기각하거나 고친 곳이 있습니다. 채택하지 않은 부분과 이유입니다.

### 6.1 제안의 일부가 기각된 곳

| CI | 기각된 제안 | 이유 | 채택한 값 |
|---|---|---|---|
| CI-02 | 한도를 4,096과 4,095로 고정한 문구 | 한도는 `limits.line_bytes`로 바뀝니다(11.3, 437줄). | "기본값이고 `limits.line_bytes`로 바뀝니다" |
| CI-02 | "다른 검사보다 먼저" `E_SIZE` | 경로 같은 파일 수준 검사가 줄 검사보다 앞입니다. | "줄 검사 중 가장 먼저" |
| CI-04 | 정지 기준 `v_max` | 관대 파서는 코드가 아는 상수를 씁니다. `v_max`는 V14의 값입니다. | "앱이 아는 가장 큰 `v`" |
| CI-04 | "시험 추가(현재 없음)" | `test_cache_rebuild.py:693`이 이미 `parse_stored_line` 경로를 시험합니다. | `eventlog` 읽기 경로 시험만 추가 |
| CI-06 | "범위 검사는 반올림 뒤" 한 줄 | 1e9 한도는 반올림 전입니다(`events.py:359-360`). | 두 검사 시점을 나눔 |
| CI-07 | "null은 타입에 null이 있는 키만" | import 장치는 `fq`, `did`, `day`, `off`에도 null을 씁니다. | 일반 장치로 한정하고 import 예외를 따로 씀 |
| CI-07 | "선택 키는 값이 없으면 생략해도 됨" | writer 규칙이고 근거가 예시 한 줄뿐입니다. | 미검증으로 이동 |
| CI-08 | 9번 "표시 없는 필드는 모두 필수" | `odid`, `rr`, `bs`, `lk`, `pe`는 선택입니다. | 필수 열 기준으로 다시 씀 |
| CI-08 | 7번 "읽은 줄을 그대로 씁니다" | 6.1 규칙 5(줄은 바꾸지 않음)와 혼동됩니다. | "다시 직렬화할 때" |
| CI-09 | 규칙 4 "반올림 뒤에 범위 검사" | 1e9 한도는 반올림 전입니다. | 두 시점 분리 |
| CI-09 | "`check_ts_bounds` 호출은 `verify.py`와 `eventlog.py`뿐" | `validate_device_stream`(`events.py:1045`)도 호출합니다. | 접기와 재구축만 재검사 안 함 |
| CI-10 | 근거 "`fold.py` 909-913행" | 그 줄은 계약 7.3 의사코드입니다. | `store/fold.py:531-537` |
| CI-11 | "한 장치 파일 안", "단일 대상과 `td` 모두 같음" | part를 넘어 이어집니다. `td` 없는 undo와 `td` 자기 장치 범위의 겹침은 통과합니다. | "줄 흐름", 코드 후속 조치 |
| CI-17 | "코드 영향 없음" | `resolve_device_fork`가 LF 없는 서버 파일을 fork로 보지 않습니다. | 코드 수정 포함 |
| CI-24 | 동결 차단 아님 | CI-02와 한 쌍입니다. 코드가 `E_SCHEMA`에서 `E_SIZE`로 바뀝니다. | 동결 차단 |
| CI-28 | "장치별 dict도 `fold`의 입력" | `fold(dict)`는 `ValueError`입니다. dict는 `fold_streams`의 입력입니다. | 쌍 입력만 |
| CI-29 | "무효 undo를 무시해도 해시가 같다", "코드 영향 없음" | L1 미통과 입력에서 거짓입니다. `_ref_fold.py`도 바꿔야 합니다. | `_ref_fold.py` 수정 포함 |
| CI-31 | "`td`가 import가 아니면 undo는 무효" | 파서가 줄을 거부합니다. `invalid_undo`는 접기 단계 진단입니다. | `E_SCHEMA` 거부 |
| CI-33 | "코드 영향 없음" | `_ref_fold.py:91-92`가 null을 `None`으로 저장합니다. | `_ref_fold.py` 수정 포함 |
| CI-34 | 969줄만 수정 | 7.5절 1007줄이 남으면 7.3과 7.5가 모순됩니다. | 두 곳 수정 |
| CI-35 | "fq, did, day 없는 줄은 두 곳에서 빠짐" | `bs`는 `day`만 보고 counter는 세 필드를 봅니다. | 규칙별 주석 |
| CI-36 | 부동소수와 문자열 규칙 누락 | 끝의 0, 지수, 정수 표기, JSON 이스케이프가 바이트를 바꿉니다. | 규칙 추가 |
| CI-38 | "내용이 다른 두 줄을 구분하지 못함" | `repr`에 `ts`와 이름이 있어 대부분 구분합니다. | 같은 `ts`와 이름의 `val` 차이만 |
| CI-42 | 안 B의 "해가 없다" | 첫 제출 규칙과 상한 없는 증가가 남습니다. | 소유자 검토 항목 추가 |
| CI-46 | "사용자 이름, 비밀번호 거부" | 빈 사용자 정보(`https://@host`)는 통과합니다. | "비어 있지 않은" |
| CI-47 | "기본값은 엄격" | `eventlog.recover_state`의 기본값은 관대입니다. | "파서의 기본값" |
| CI-48 | 유니코드 공백 무언급 | U+00A0 줄이 빈 줄로 읽힙니다. | 미검증으로 추가 |
| CI-60 | "6자리 반올림한 값으로 비교" | `_close`는 반올림하지 않고 허용 오차 + 5e-7을 씁니다. | 코드대로 |
| CI-64 | 근거 "최대 528,383" | CI-15 규칙에서 writer의 최대는 524,287입니다. | 근거 문장 수정 |
| CI-66 | 계약 본문에 모듈과 함수 이름 | 계약은 src 경로를 쓰지 않습니다(grep 0건). | 동작만 적음 |
| CI-66 | "봉인 오프셋은 복구할 수 없다" | 값은 서버 크기로 복구됩니다. 복구 못 하는 것은 봉인한 id 목록입니다. | 추측으로 표시 |
| CI-20 | 동결 차단 아님 | `E_PATH` 거부 경계가 계약에 들어옵니다. | 동결 차단 |
| CI-12 | 삽입 위치 "4.2절 `규칙입니다.` 앞" | 그 줄이 계약에 여섯 개 있습니다. | 303줄로 고정 |
| CI-12 | "한 notetype 안에서 id가 겹치면" | 필드와 템플릿은 `used` 집합이 따로입니다. | "같은 종류 안에서" |
| CI-12 | 종류 목록의 `note` | `note_id`는 80비트 16자이고 4.3절 규칙입니다. | 종류에서 뺌 |
| CI-13 | "500 이상을 `c500`으로 합치고 경고" | 번호 500은 정상 번호입니다. | "501 이상" |
| CI-14 | "읽을 때 모든 항목에서 검사" | 항목 키가 아닌 card_key의 깊이 초과는 해석 때 오류입니다. | 두 불릿으로 나눔 |
| CI-27 | 741줄 한 줄 치환 | 746, 747줄을 덮지 못하고 CI-01과 충돌합니다. | CI-01에 병합 |
| CI-49 | "같은 원본 이름이 다른 내용이면 오류" | `A.png`와 `a.png`는 오류가 아니라 접미사 충돌입니다. | "정규화 전 글자 그대로 같을 때" |
| CI-49 | "접미사 뒤에는 항상 stem을 자름" | 확장자가 길면 120 byte를 못 맞춥니다. | 이때는 오류 |
| CI-50 | "저장소의 모든 경로에 같은 검사" | V01-V03은 예약 이름을 검사하지 않습니다. | 덱 저장소로 한정 |
| CI-50 | "`com0`과 `lpt0`은 일부 Windows에서 예약이 아님" | 소스로 확인하지 못했습니다. | 추측으로 표시 |
| CI-51 | "id로 만드는 경로" | `decks/<deck-slug>/`를 빼는 것처럼 읽힙니다. | "정규식으로 정하는 경로" |
| CI-51 | "대소문자만 다른 이름은 어느 경우에도 거부" | `find_case_collisions`는 파일만 비교합니다. | "대소문자만 다른 파일 경로" |
| CI-52 | "NFC로 바꾼 뒤 casefold" | 코드는 NFC, casefold, NFC 세 단계입니다. | 세 단계로 씀 |
| CI-53 | "최상위 키를 정렬"만 | 4.3 예시의 키 순서와 모순입니다. | 저장 순서를 적음 |
| CI-53 | 구분자와 이스케이프 무언급 | 다른 구현이 다른 바이트를 씁니다. | 규칙 추가 |
| CI-53 | 동결 차단 근거 T04 | T04는 한 구현 안에서는 통과합니다. | golden 바이트와 diff 안정성 |

### 6.2 채택하지 않은 대안

| CI | 대안 | 채택하지 않은 이유 |
|---|---|---|
| CI-06 | 7자리 이상 소수 입력을 `E_SCHEMA`로 거부 | 비규격 도구의 줄을 막고 코드와 시험을 바꿔야 합니다. |
| CI-07 | 정규형에서 null과 생략을 같게 봄 | 중복 검출이 느슨해집니다. |
| CI-20 | 99번 part만 한도 초과 허용 | V10과 충돌합니다. |
| CI-34 | learn 줄을 `cnt`에서 뺌 | `deck_day` 행과 캐시 표 키를 바꿉니다. |
| CI-63 | 로컬 L1에서만 경고로 낮춤 | 로컬과 서버 판정이 갈라집니다. |
| CI-14 | 노트 항목을 먼저 해석 | 같은 입력에서 다른 card_key가 나옵니다. |

## 7. 제안 사이 모순과 cross-cluster 메모

### 7.1 묶음 안의 모순 (검증이 찾은 것)

모두 5절의 new_text에서 해소했습니다. 해소 방법을 적습니다.

| 묶음 | 모순 | 해소 |
|---|---|---|
| G02 | CI-02는 `E_SIZE`, V04는 `E_SCHEMA`로 같은 조건을 다룹니다. CI-24가 false이고 CI-02가 true였습니다. | 둘 다 동결 차단으로 맞추고 함께 적용합니다. |
| G02 | CI-03 권고의 중첩 키 순서 문장이 어느 new_text에도 없었습니다. | 6.1 규칙 3의 추가 편집으로 5.2절 CI-03에 넣었습니다. |
| G02 | CI-06의 "범위 검사는 반올림 뒤"가 1e9 한도와 충돌했습니다. | 두 시점으로 나눴습니다. |
| G02 | CI-04의 알 수 없는 `k` 건너뛰기와 14.2의 "새 `k`는 `v`를 올림"이 어긋납니다. | 8.3을 따라 관대 파서가 건너뜁니다. 14절 묶음이 다르게 정하면 CI-04의 세 번째 항목을 바꿉니다. |
| G03 | CI-09의 `ts<1`은 `E_SCHEMA`, 하한 미만은 `E_TS`입니다. 6.2 표(600줄)와 V08에는 "하한 `E_TS`"만 있습니다. | 6.4.1에 두 층을 적고 V05가 `ts<1`을 먼저 잡는다고 밝혔습니다. |
| G03 | CI-09가 6.6절 `undo`의 `tgt`, `seq` 행을 6.4.1에 넣었고 `to >= tgt`는 빠졌습니다. | 6.4.1에서 undo 행을 빼고 6.6이 정하게 했습니다. |
| G04 | CI-29는 규칙 2, 3, 5, 8을, CI-30은 2, 3, 5만 썼습니다. | 2, 3, 5, 8과 `to < tgt`로 통일했습니다. |
| G04 | CI-31의 "무효"와 CI-29, CI-30의 `invalid_undo`가 같은 말을 다르게 썼습니다. | CI-31은 서버 거부(`E_SCHEMA`), 나머지는 접기 진단입니다. |
| G04 | CI-11은 규칙 4만 고쳐 V09 행(1523줄)과 어긋납니다. | V09 행도 함께 고칩니다. |
| G05 | CI-64의 근거가 CI-15 규칙과 달랐습니다. | 근거 문장을 CI-15 쪽으로 고쳤습니다. |
| G05 | CI-20은 `E_PATH` 빈틈을 근거에만, CI-23은 규칙 4에 썼습니다. | CI-20이 6.9 표에도 쓰고 동결 차단으로 올렸습니다. |
| G05 | CI-21의 새 항목이 6.9의 "월 기준" 행과 부딪힙니다. | 예외라고 밝혔습니다. |
| G05 | CI-22는 "전송 범위는 항상 LF로 끝난다"고 단정했습니다. | 동기화 계층의 요구로 바꿨습니다. |
| G06 | CI-34는 "`ms`는 모든 버킷이 더한다", CI-35는 필드가 없으면 `ms`를 더하지 않습니다. | CI-34를 "`fq`, `did`, `day`가 있는 모든 줄"로 고쳤습니다. |
| G06 | CI-37과 CI-39의 "접기는 덱을 모릅니다"가 7.1과 8.3의 "덱 체크아웃이 입력"과 충돌해 보입니다. | "접기 함수는"으로 한정했습니다. |
| G06 | CI-28의 dict 입력 문장이 `fold_streams`와 섞였습니다. | dict를 `fold_streams`로 분리했습니다. |
| G07 | CI-36과 CI-61이 인접한 불릿을 각각 고쳐 1123줄 불릿이 홀로 남습니다. | CI-36 old_text를 1122-1123줄로 넓히고 CI-61을 먼저 적용합니다. |
| G07 | CI-61의 "learn 구간 수가 digest에 들어감"이 7.3과 7.5의 "`ms`만"과 충돌해 보입니다. | 한도 계산 기준의 말이라고 풀었습니다. |
| G07 | CI-63의 `E_SCHEMA` 거부와 6.6 규칙 7의 읽는 쪽 동작이 달라 보입니다. | 검증기와 읽는 쪽을 나눠 적었습니다. |
| G08 | CI-17은 LF 없는 서버 파일을 fork로 쓰지만 처리는 fork가 아닙니다. | 코드 수정을 권고합니다. |
| G08 | CI-18의 잠금 새로 쥐기와 9.4 1단계(잠금을 쥔 채 flush)의 수명이 어긋납니다. | 6.10 묶음이 맞춥니다. 8절에 둡니다. |
| G08 | CI-18의 "새 장치 id를 기억"과 CI-66의 `sync-state.json`은 저장 위치가 없습니다. | 4.2 또는 9.1 묶음이 정합니다. |
| G08 | CI-17은 감지를 9.6에, CI-66은 9.4에 씁니다. | 9.4 4단계 근처에 감지 규칙을 모으고 9.6은 참조만 하는 편이 낫습니다. |
| G09 | CI-42 안 B의 첫 제출 규칙(1 고정)이 오프라인 동의 뒤 끄기와 켜기에서 막힙니다. | 소유자 검토 항목에 넣었습니다. |
| G09 | CI-45는 CI-43의 넷째 검사를 참조합니다. | 두 수정을 함께 적용합니다. |
| G10 | CI-46은 오류를 거부 코드처럼 썼고, CI-48 메모는 학습자 탓으로 보이는 `E_SCHEMA`를 피하라고 합니다. | 파서 분류와 제출 거부 코드를 구분했습니다. |
| G10 | CI-47은 5.2의 "roster 관대 모드 없음"을 가정하고, 이 문장은 CI-48이 추가합니다. 순환 참조입니다. | CI-46, CI-47, CI-48을 함께 적용합니다. |
| G10 | CI-46의 "파일 전체를 거부"가 CI-47의 관대 읽기와 충돌해 보입니다. | 첫 문단에 알 수 없는 키 예외를 넣었습니다. |

### 7.2 묶음 사이의 의존과 모순

여러 묶음이 같은 계약 문장을 건드립니다. 한 번에 정해야 하는 조합입니다.

1. 알 수 없는 `k`와 알 수 없는 키를 다루는 문장은 다섯 항목에 걸칩니다. CI-04, CI-38, CI-47, CI-57, CI-10(8번 규칙)입니다. 8.3 규칙 7, 14.2, 6.1 규칙 9, 6.5가 같은 말을 해야 합니다. 14.2는 "새 `k`는 `v`를 올림", 8.3은 "알 수 없는 `k`는 건너뜀"입니다. 현재 안은 검증기가 거부하고 앱은 알려진 `v`의 줄에서 건너뜁니다.
2. V09의 수락 범위는 CI-11, CI-31, CI-63, CI-18이 정합니다. 11.2 V09 행을 한 번만 고칩니다. CI-18 선택지 C는 `td`를 넓히므로 CI-31과 CI-63의 문구를 함께 바꿔야 합니다.
3. digest 입력은 CI-16, CI-33, CI-34, CI-35, CI-36, CI-61이 바꿉니다. `app` 줄, `deck_day`의 learn 행, `deck_ms`, `bury` 원 레지스터가 모두 들어갑니다. 8.4 담당과 7.3, 7.5 담당이 한 번에 맞춥니다.
4. 부동소수 바이트는 CI-06(6.1 규칙 8), CI-09(6.4.1), CI-36(8.4)에 걸칩니다. 6.4.1과 8.4는 6.1을 가리키게 줄입니다. DV-20은 FSRS 안정성과 난이도를 캐시에서 4자리로 정규화한 층이라 이 규칙과 다릅니다. 8.5 L3 허용 오차와 혼동하지 않습니다.
5. 줄 크기와 part 크기는 CI-02, CI-24, CI-15, CI-19, CI-64, CI-20, CI-23에 걸칩니다. 6.9와 11.3 표에 "(LF 포함)"을 덧붙이는 편집이 필요합니다. 11.2 V01에 part 번호 빈틈 `E_PATH`를 더할지 서버 검증기 묶음이 정합니다. 추측입니다: seq가 이어지면 빈틈 있는 part 번호도 V07을 통과합니다. writer는 이를 만들지 않습니다.
6. alias 해석은 CI-14(4.4)와 CI-32(7.3)에 걸칩니다. 4.4 첫 항목은 card_key만 말하므로 note_id도 `notes`로 해석한다고 더합니다. deck_id는 해석하지 않으므로 4.4를 고치는 쪽이 덱 alias를 조용히 더하면 안 됩니다. 코드는 aliases 해시를 캐시 키에 넣습니다(`store/rebuild.py:170`). 8절 묶음은 `aliases.json` 변경이 전체 재접기를 일으킨다는 문장을 확인합니다.
7. "접기 함수는 덱을 모른다"(CI-37, CI-39)는 7.1 원칙 1과 8.3 규칙 1을 같은 층위로 맞춥니다. 캐시 층이 `pos`와 orphan 목록을 덱에서 채웁니다.
8. fork와 동기화는 CI-17, CI-18, CI-22, CI-66, CI-42에 걸칩니다. 새 장치 id의 저장 위치를 정해야 합니다. 9.2절의 장치 수 상한 32개는 백업 복원마다 새 id를 만드는 CI-17 경우에서 더 빨리 소진됩니다. 상한을 다루는 묶음이 확인합니다. CI-42 안 B를 고르면 9.6절 묶음은 epoch가 1씩만 오른다고 가정하면 안 됩니다.
9. 11.3절 한도 표는 CI-46의 키 이름 대응표와 이름이 같아야 합니다. `ts_future_ms` 행이 11.3에 없습니다. E_STALE 행은 profile rev 거부(CI-41)를 포함하도록 11.3 묶음이 보강합니다. 운영자 파일(course.json, roster.yml)이 깨졌을 때의 코드도 11.3에 없습니다.
10. 4.2 id 표에 `course_id` 행이 없습니다(CI-46). 4.2 묶음이 같은 형식과 생성 방법(`os.urandom(8)`의 앞 60비트)을 더할 수 있습니다. 현재 `course_id`를 만드는 코드는 없습니다.
11. 4.2 경로 규칙의 확장(CI-50)은 11.2 V01, V03의 경로 검사 문구와 겹칩니다. 11.2 묶음은 같은 거부 목록을 인용만 하고 따로 정의하지 않습니다. V01의 "소문자화 중복" 문구와 8.4절 verify 표 L0 행의 "대소문자 중복"은 CI-52와 같은 뜻으로 맞춥니다.
12. 시험 목록(17절)과 18절 열린 항목은 여러 곳에서 갱신됩니다. CI-49와 CI-53의 새 시험(접미사 재충돌, 태그 정렬), CI-40의 시험 위치, CI-12의 원본 키와 CI-53의 대소문자 차이(18절 미검증), CI-13의 18.1절과 O12, K7(CI-18)입니다.
13. CI-26(K10 Windows)은 13.4 플랫폼 표와 직접 충돌하지 않습니다. 그러나 writer 미지원이 Windows 출시 범위에 영향을 줍니다.
14. CI-44는 10.5절 E2(roster를 `erased`로 표시)가 K5 판정(T9 뒤)보다 먼저일 수 있다는 점과 겹칩니다. 10.4절 운영자 화면은 "동의 갱신 필요"를 sync 상태와 무관하게 판정하고 코드의 `derive_state`는 sync 꺼짐을 먼저 봅니다. 10.4 묶음이 무엇을 먼저 보일지 정합니다.
15. CI-43의 "서버의 profile 또는 같은 제출의 profile" 중 둘이 다르면 어느 쪽을 쓰는지 계약에 없습니다. 추측입니다: 같은 제출의 profile이 우선입니다.
16. 5.3절 쓰기 규칙 2의 `rev` 동점 규칙(`updated_at`, sha256)은 서버에서 쓸 수 없습니다. 서버는 `rev`가 크지 않으면 `E_STALE`입니다. 동점 규칙은 로컬 장치끼리와 병합에서만 의미가 있습니다. 동기화 묶음(9절, 11.4절)이 확인합니다. sha256 동점 규칙은 profile.json 바이트가 정규 직렬화여야 일관됩니다(CI-45의 항목 순서).
17. 6.2의 `ts` 쓰기 규칙(캐시 최대 `ts`+1)은 다른 장치의 `ts`가 벽시계보다 10분 넘게 앞서면 새 줄이 로컬 `E_TS` 상한을 넘길 수 있습니다(CI-62). 6.2와 9.8 묶음이 다루는지 확인합니다.
18. CI-59의 L2 "오늘"(UTC 날짜)은 7.5절 rollover 기준 "오늘"과 다를 수 있습니다. 7.5 묶음이 정의하면 `verify.py`의 `_compare_cache`를 맞춥니다.
19. CI-56은 8.3 규칙 8의 캐시 표 목록에 `evgroup`, `cancel`, `files`, `issues`가 빠졌음을 드러냈습니다. `card-db-schema.md`를 다시 쓰는 묶음이 반영합니다.
20. CI-55는 B12 전체 재구축 경로가 digest 불일치뿐 아니라 prefix 불일치와 파일 소실에서도 들어간다고 밝힙니다. 8.2 다이어그램 간선 수정이 필요하면 8.2 묶음과 조율합니다.
21. CI-01과 CI-27의 일괄 치환은 2.3절 표(124줄), 11.4절(1648, 1660, 1666줄), `anki-port-plan-v2.md` 3148-3160, 4047-4065줄에도 적용합니다.
22. CI-13 선택지 A를 고르면 계획 v2(1534, 2251, 2560줄), 18.1절 열린 항목, 13.3절 oracle 항목 O12가 일치합니다. B를 고르면 계획 쪽 문구를 고칩니다.
23. CI-49와 CI-52는 소문자화 방식이 다릅니다. `plan_media_names`는 `str.lower()`를, `find_case_collisions`는 casefold를 씁니다. `ß.png`와 `ss.png`는 접미사 없이 남지만 `check_tree`가 충돌로 거부할 수 있습니다. CI-49 묶음이 코드나 문구로 닫습니다.

### 7.3 권고하는 적용 순서

1. CI-01, CI-27: 일괄 치환입니다. CI-27은 CI-01에 병합되므로 한 번만 적용합니다. 다른 항목과 독립입니다.
2. CI-02와 CI-24, CI-15와 CI-64와 CI-19: 줄 크기와 part 크기입니다.
3. CI-61, 그다음 CI-36, 그다음 CI-34와 CI-35: digest 정의입니다. 소유자 확인을 받습니다.
4. CI-16과 CI-33, CI-11과 CI-31과 CI-63: cfg와 undo입니다. CI-18 결정 뒤에 V09를 확정합니다.
5. CI-46, CI-47, CI-48: 한 변경입니다.
6. CI-07, CI-08, CI-09, CI-10: 6.3-6.5 표 주변입니다.
7. 나머지는 순서와 무관합니다.

## 8. 소유자가 결정해야 할 항목과 선택지

소유자 결정이 필요한 항목은 세 건입니다. 아래에 추천과 이유를 적습니다. 추천은 제안이고 결정이 아닙니다.

### 8.1 CI-13 cloze 번호 상한

| 선택지 | 내용 | 코드 영향 |
|---|---|---|
| A (추천) | 상한을 500으로 줄입니다. 정규식은 `c([1-9][0-9]?\|[1-4][0-9]{2}\|500)`입니다. importer가 501 이상을 `c500`으로 합치고 경고합니다. | `ids.py` `CLOZE_MAX`와 그 검사, 두 정규식, `common.schema.json` 두 패턴, `test_ids.py`의 c999와 c1000 시험을 바꿉니다. |
| B | 999를 유지합니다. 계약은 추측 문장을 지우고 "Anki 상한은 500이고 501-999는 쓰지 않으며 importer가 `c500`으로 합칩니다"를 더합니다. | 코드와 시험이 그대로입니다. 쓰이지 않는 키를 검증기가 받아들입니다. |

추천 이유입니다.

- Anki 소스(`rslib/src/notetype/cardgen.rs:169`)가 ord를 499로 제한합니다. 501-999의 card_key는 어떤 카드도 가리킬 수 없습니다.
- 계획 v2가 이미 같은 결정(L1)을 기록했습니다.
- 동결 뒤에는 상한을 줄이면 기존 기록을 거부할 수 있으므로 지금이 아니면 어렵습니다.

### 8.2 CI-18 fork 때 전송한 줄을 되돌리는 undo

| 선택지 | 내용 | 장점 | 단점 |
|---|---|---|---|
| A | 현재 코드를 유지합니다. 이미 전송한 줄을 가리키는 미전송 undo의 대상 줄을 새 장치에 복사하고 undo가 복사본을 가리킵니다. | 형식 변경이 없습니다. | 복사본만 취소됩니다. 옛 장치의 원본이 남아 undo가 사라집니다. 계약에 "효과를 잃을 수 있습니다"를 적어야 합니다. |
| B | 그런 undo를 버리고 학습자에게 알립니다. 복사본을 만들지 않습니다. | 줄 수가 줄고 동작이 정직합니다. 형식 변경이 없습니다. | undo 의도를 잃는 점은 A와 같습니다. |
| C (추천) | 6.6절 `td`를 import 장치 전용에서 같은 학습자의 어느 장치든 허용으로 넓힙니다. fork 때 옮긴 undo가 옛 장치 줄을 `td`로 가리킵니다. | undo가 정확히 유지됩니다. fold가 이미 장치별 범위를 지원합니다(계약 856줄). | 이벤트 스키마와 V09, `events.py`의 `td` 검증, 서버 검증기, 시험이 바뀝니다. |

추천 이유입니다.

- 추측입니다: fork 때 옮긴 undo는 드물지만 학습자 의도를 잃으면 안 됩니다. 동결 전이라 바꾸는 비용이 작습니다.
- 선택지 C를 고르면 두 가지를 더 정합니다. 서버에 같은 대상의 undo가 이미 있으면 옮긴 undo를 버립니다. 6.6절 `td` 행, 규칙 3, V09, 7.4절 예시, 0.1절 "사용자 선택 대기" 표를 같은 묶음으로 고칩니다.
- 소유자가 A나 B를 고르면 9.6절 4단계의 마지막 두 문장만 바꿉니다. 3-6단계의 나머지와 "미검증" 문장은 선택과 무관합니다.
- 함께 정할 일입니다. 새 장치 id의 저장 위치(`sync-state.json` 밖), 갈림 처리의 잠금 수명(9.4 1단계와 충돌), CI-17의 `resolve_device_fork` 수정입니다.

### 8.3 CI-42 sync.epoch 증가 규칙

| 선택지 | 내용 | 장점 | 단점 |
|---|---|---|---|
| A (구현 그대로) | epoch는 같거나 새 `sync.enabled`가 true일 때 정확히 +1입니다. 꺼짐에서 켜짐은 정확히 +1입니다. | 가장 엄격합니다. | 오프라인에서 끄기와 켜기를 두 번 하거나 끄기로 끝나면 앱이 막힙니다. |
| B (추천) | epoch는 줄지 않습니다. 저장된 값이 꺼짐이고 새 값이 켜짐이면 저장값보다 커야 합니다. 그 밖의 증가도 받습니다. | 앱이 막히지 않습니다. 서버는 오프라인 끄기와 켜기를 볼 수 없습니다. | 서버가 epoch 증가 사유를 검증하지 못합니다. |
| B 변형 | B에 상한(저장값+32)을 둡니다. | 비정상 증가만 막습니다. | 상한 값은 추측입니다. |

함께 정할 일입니다.

- 첫 제출 epoch를 1 이상으로 넓힐지 정합니다. 오프라인 동의 뒤 끄기와 켜기를 하고 처음 올리면 epoch가 2라서 막힙니다. 추측입니다: 드문 경우입니다.
- 상한이 없으면 코드의 epoch 상한(2^53-1)까지 올릴 수 있습니다. 해는 학습자 본인에게만 갑니다.
- 안 B를 고르면 `check_write`의 step 검사와 `test_epoch_rules`의 jump, odd, 켜짐/1에서 꺼짐/2 사례를 고칩니다.

### 8.4 소유자 확인을 권하는 항목 (선택이 아니라 확인)

아래는 소유자 결정 항목이 아닙니다. 그러나 동결 전에 한 번 보여야 안전합니다.

| CI | 확인할 내용 | 이유 |
|---|---|---|
| CI-34 | digest에 learn 구간 행을 넣는 현재 동작을 유지합니다. | digest 바이트가 달라집니다. 대안은 `cnt`에서 빼는 것입니다. |
| CI-09 | `dec`, `s`, `d`를 범위 없이 두고 `left`, `fac`에 O03 표시를 답니다. | 추측입니다: 좁히지 않는 쪽이 안전합니다. 동결 뒤 좁히면 호환이 깨집니다. |
| CI-12 | 원본 키 문자열(Anki 숫자 id의 십진 표기 등)을 importer 명세(S02)에서 정합니다. | 정하지 못하면 해당 문장을 18.1절 열린 항목으로 옮깁니다. |
| CI-11 | `_check_undo`가 `td` 없는 undo와 `td` 자기 장치 범위의 겹침도 거부하게 고칠지 정합니다. | 코드를 고치거나 계약에 예외로 씁니다. |
| CI-06, CI-07 | 채택하지 않은 대안(7자리 이상 거부, null과 생략 동일)을 원하는지 확인합니다. | 6.2 기각 목록에 있습니다. |
| CI-44 | K1의 T7에서 sync를 끄는 선택과 미전송 줄 봉인의 연결을 확인합니다. | 서버의 이벤트 수락 범위를 바꿉니다. 코드에 봉인이 없습니다. |
| CI-04, CI-47 | 알 수 없는 `k`를 관대 파서가 건너뛰는 안을 확인합니다. | 14.2 쪽(거부)을 택해도 호환 문제는 없습니다. 추측입니다. |
| CI-51 | 루트 파일(`LICENSE`, `README.md`)에 소문자를 강제할지 정합니다. | 현재 코드와 계획에는 그 요구가 없습니다. |
| CI-46 | `_https_url`이 빈 사용자 정보(`https://@host`)도 거부하게 조일지 정합니다. | 조이면 코드 변경이 필요합니다. |
| CI-60 | L3 허용 오차의 임시 기본값 0을 O09 측정까지 쓸지 확인합니다. | 추측입니다: f32와 f64 차이로 0은 엄격할 수 있습니다. |
| CI-17, CI-25, CI-38 | 코드 수정을 함께 하는 항목입니다. 공수를 확인합니다. | `resolve_device_fork`, 앱 접합 함수, `UnknownEvent` 정규형입니다. |
| CI-29, CI-33 | 참조 구현 `tests/spec/_ref_fold.py`를 함께 고칩니다. | 계약을 글자 그대로 옮긴 독립 시험축이 어긋납니다. |
| O03 | `fac`와 `left`의 새 규칙(4절)을 6.4에 반영합니다. | 계약이 측정과 다릅니다(DV-18). |

## 9. 부록

### 9.1 CI id와 구현자 대응표

구현자는 입력 파일 `contract_issues_only.json`의 `impl` 값입니다. 구현자별 범위입니다.

| 구현자 | CI id | 건수 |
|---|---|---|
| a1 | CI-01 ~ CI-16 | 16 |
| b1 | CI-17 ~ CI-27 | 11 |
| b2 | CI-28 ~ CI-40 | 13 |
| b3 | CI-41 ~ CI-54 | 14 |
| c1 | CI-55 ~ CI-66 | 12 |

항목별 표입니다. 동결은 freeze_blocking입니다. 검증은 confirmed, revised입니다. 미검증은 없습니다.

| CI | 구현자 | 묶음 | 계약 절 | resolution_kind | 동결 | 검증 |
|---|---|---|---|---|---|---|
| CI-01 | a1 | G01 | 4.2, 6.8 | editorial_only | 아니오 | confirmed |
| CI-02 | a1 | G02 | 6.1 | contract_edit_to_match_code | 예 | revised |
| CI-03 | a1 | G02 | 6.5 | contract_edit_to_match_code | 예 | confirmed |
| CI-04 | a1 | G02 | 6.1 | contract_edit_to_match_code | 예 | revised |
| CI-05 | a1 | G02 | 6.1 | contract_edit_to_match_code | 아니오 | confirmed |
| CI-06 | a1 | G02 | 6.1 | contract_edit_to_match_code | 예 | revised |
| CI-07 | a1 | G02 | 6.3 | contract_edit_to_match_code | 예 | revised |
| CI-08 | a1 | G03 | 6.3 | contract_edit_to_match_code | 예 | revised |
| CI-09 | a1 | G03 | 6.4 | contract_edit_to_match_code | 예 | revised |
| CI-10 | a1 | G03 | 6.5 | contract_edit_to_match_code | 예 | revised |
| CI-11 | a1 | G04 | 6.6, V09 | contract_edit_plus_small_code_fix | 예 | revised |
| CI-12 | a1 | G01 | 4.2 | contract_edit_to_match_code | 예 | revised |
| CI-13 | a1 | G01 | 4.2 | owner_decision_needed | 예 | confirmed |
| CI-14 | a1 | G01 | 4.4 | contract_edit_to_match_code | 예 | revised |
| CI-15 | a1 | G05 | 6.9 | contract_edit_to_match_code | 예 | revised |
| CI-16 | a1 | G04 | 6.7 | contract_edit_to_match_code | 예 | confirmed |
| CI-17 | b1 | G08 | 9.6 | editorial_with_code_fix | 아니오 | revised |
| CI-18 | b1 | G08 | 9.6 | owner_decision_needed | 예 | revised |
| CI-19 | b1 | G05 | 6.9 | editorial_only | 아니오 | confirmed |
| CI-20 | b1 | G05 | 6.9 | contract_edit_to_match_code | 예 | revised |
| CI-21 | b1 | G05 | 6.9 | contract_edit_to_match_code | 아니오 | revised |
| CI-22 | b1 | G05 | 6.10 | contract_edit_to_match_code | 아니오 | revised |
| CI-23 | b1 | G05 | 6.10 | contract_edit_to_match_code | 아니오 | confirmed |
| CI-24 | b1 | G02 | 11.2 V04 | contract_edit_to_match_code | 예 | revised |
| CI-25 | b1 | G05 | 6.10 | contract_edit_with_new_code | 아니오 | revised |
| CI-26 | b1 | G05 | 6.10 | contract_edit_to_match_code | 아니오 | confirmed |
| CI-27 | b1 | G01 | 6.8 | editorial_only | 아니오 | revised |
| CI-28 | b2 | G06 | 7.3 | contract_edit_to_match_code | 아니오 | revised |
| CI-29 | b2 | G04 | 7.3 | contract_edit_plus_ref_fold_update | 아니오 | revised |
| CI-30 | b2 | G04 | 6.6 | contract_edit_to_match_code | 아니오 | revised |
| CI-31 | b2 | G04 | 6.6 | contract_edit_to_match_code | 예 | revised |
| CI-32 | b2 | G06 | 7.3, 7.2 | contract_edit_to_match_code | 예 | revised |
| CI-33 | b2 | G04 | 7.3, 7.2 | contract_edit_plus_ref_fold_update | 예 | revised |
| CI-34 | b2 | G06 | 7.3, 7.5 | contract_edit_to_match_code | 예 | revised |
| CI-35 | b2 | G06 | 7.3 | contract_edit_to_match_code | 예 | revised |
| CI-36 | b2 | G07 | 8.4 | contract_edit_to_match_code | 예 | revised |
| CI-37 | b2 | G06 | 7.2 | contract_edit_to_match_code | 아니오 | confirmed |
| CI-38 | b2 | G06 | 7.3 | contract_edit_plus_code_fix | 아니오 | revised |
| CI-39 | b2 | G06 | 7.8 | contract_edit_to_match_code | 아니오 | confirmed |
| CI-40 | b2 | G06 | 17 (수정 없음) | already_consistent | 아니오 | confirmed |
| CI-41 | b3 | G09 | 11.2 V11 | contract_edit_to_match_code | 예 | confirmed |
| CI-42 | b3 | G09 | 5.3 | owner_decision_needed | 예 | revised |
| CI-43 | b3 | G09 | 11.2 V13 | contract_edit_to_match_code | 예 | confirmed |
| CI-44 | b3 | G09 | 10.2 | contract_edit_to_match_code | 아니오 | confirmed |
| CI-45 | b3 | G09 | 5.3 | contract_edit_to_match_code | 예 | confirmed |
| CI-46 | b3 | G10 | 5.1 | contract_edit_to_match_code | 예 | revised |
| CI-47 | b3 | G10 | 14.2 | contract_edit_to_match_code | 예 | revised |
| CI-48 | b3 | G10 | 5.2 | contract_edit_to_match_code | 예 | revised |
| CI-49 | b3 | G01 | 4.2 | contract_edit_to_match_code | 예 | revised |
| CI-50 | b3 | G01 | 4.2 | contract_edit_to_match_code | 예 | revised |
| CI-51 | b3 | G01 | 4.2 | contract_edit_to_match_code | 아니오 | revised |
| CI-52 | b3 | G01 | 4.2 | editorial_only | 아니오 | revised |
| CI-53 | b3 | G01 | 4.3 | contract_edit_to_match_code | 예 | revised |
| CI-54 | b3 | G10 | 수정 없음 | already_consistent | 아니오 | revised |
| CI-55 | c1 | G07 | 8.3 | contract_edit_to_match_code | 아니오 | confirmed |
| CI-56 | c1 | G07 | 8.3 | contract_edit_to_match_code | 아니오 | confirmed |
| CI-57 | c1 | G07 | 8.3 | contract_edit_to_match_code | 아니오 | confirmed |
| CI-58 | c1 | G07 | 8.4 | contract_edit_to_match_code | 아니오 | confirmed |
| CI-59 | c1 | G07 | 8.4 | contract_edit_to_match_code | 아니오 | confirmed |
| CI-60 | c1 | G07 | 8.4 | contract_edit_to_match_code | 아니오 | revised |
| CI-61 | c1 | G07 | 8.4 | contract_edit_to_match_code | 예 | revised |
| CI-62 | c1 | G07 | 6.2 | contract_edit_to_match_code | 아니오 | confirmed |
| CI-63 | c1 | G07 | 6.6 | contract_edit_to_match_code | 예 | revised |
| CI-64 | c1 | G05 | 11.3 | contract_edit_to_match_code | 예 | revised |
| CI-65 | c1 | G07 | 8.3 | contract_edit_to_match_code | 아니오 | confirmed |
| CI-66 | c1 | G08 | 9.4, 9.1 | contract_edit_to_match_code | 아니오 | revised |

### 9.2 중복과 같은 결정을 공유하는 항목

입력 파일이 지적한 중복입니다.

| 중복 | 설명 |
|---|---|
| CI-01, CI-27 | 6.8 예시 장치 id `d-k3q7x2m9a4tb`의 숫자 9가 `[a-z2-7]` 밖입니다. CI-27은 A1 보고를 다시 적었습니다. 한 번의 치환으로 닫습니다. |
| CI-15, CI-19 | 6.9 "524,288바이트에 이르기 전"을 같은 `should_roll_over`로 읽은 같은 모호점입니다. CI-19는 예시만 더합니다. |
| CI-36, CI-61 | 8.4 digest 입력 목록은 있고 바이트 형식이 없습니다. `bury` 원 레지스터와 `deck_ms`를 포함한다는 같은 문제입니다. CI-61은 캐시 쪽 시각입니다. |
| CI-04, CI-47 | V05의 알 수 없는 키 거부와 14.2의 무시 규칙 충돌을 `strict` 기본값과 `strict=False`로 푼 같은 문제입니다. CI-04는 이벤트, CI-47은 Profile, Course, Note입니다. |

이 문서가 추가로 찾은, 같은 결정을 공유하는 쌍입니다.

| 항목 | 공유하는 결정 |
|---|---|
| CI-02, CI-24 | 줄 크기는 `E_SIZE`이고 V04는 CR만 봅니다. |
| CI-16, CI-33 | cfg `app`의 null은 쓴 장치의 항목만 지웁니다. |
| CI-11, CI-30 | 6.6 규칙 4의 `double_undo` 경고와 나중 정렬 키 규칙입니다. 규칙 4는 CI-11이 씁니다. |
| CI-29, CI-30 | `invalid_undo`와 `dangling_undo`의 구분입니다. 규칙 번호를 같게 씁니다. |
| CI-34, CI-61 | learn 구간 수가 digest에 들어가고 한도에는 안 들어갑니다. |
| CI-07, CI-08 | 6.3 각주의 null과 생략입니다. 한 문단으로 합칩니다. |
| CI-20, CI-23 | part 번호 빈틈은 `E_PATH`입니다. |
| CI-17, CI-66 | 서버에만 있는 내 장치 파일과 서버가 더 긴 파일은 fork입니다. |
| CI-04, CI-38, CI-47, CI-57 | 알 수 없는 `k`와 `ovr` op, `cfg` 키는 관대 파서가 건너뜁니다. |
| CI-46, CI-47, CI-48 | 14.2의 엄격과 관대 구분이 5.1과 5.2를 가리킵니다. |
| CI-37, CI-39 | 접기 함수는 덱을 모릅니다. |
| CI-50, CI-52 | 11.2 V01과 V03의 경로 검사 문구를 4.2와 맞춥니다. |

### 9.3 관련 deviations

입력 `deviations_only.json`의 항목 중 계약 개정과 관련된 것입니다. 구현자 열은 deviation 보고자 묶음입니다.

| DV | 보고자 | 내용 | 관련 CI와 영향 |
|---|---|---|---|
| DV-18 | c | 6.4가 FSRS에서 `after.fac`를 0이라고 적었지만 oracle은 복습 카드에서 2500을 유지합니다. O03 불일치입니다. | 4절 O03. CI-09의 `fac` 범위 행 |
| DV-19 | c | 6.3 `rk` 0-5와 (`rk`, `fac`) 해석(O01)은 `rk` 0-3과 cram만 확인됐고 `rk` 4와 5는 O07로 남았습니다. | 13절 O01, O03, O08의 확인 상태. 4절의 `rev.fac` 규칙 |
| DV-20 | c | 6.1 규칙 8의 6자리 반올림과 달리 FSRS 안정성과 난이도는 캐시에서 4자리로 정규화했습니다. | CI-06, CI-09, CI-36. digest와 L3 허용 오차의 층 구분 |
| DV-23 | c | `data-contract.md`의 예시 Python 코드 블록이 `ruff format --check`에 실패합니다. | 이 문서는 코드 블록 대신 인용 블록과 `text` 블록을 씁니다. 계약 본문 서식은 별도 문제입니다. |
| DV-59 | e | github-contract 스파이크 문서의 명령을 실행하지 못했습니다. dulwich, device flow, 무료 계정 한도가 11.4와 11.5의 가정과 맞는지 미검증입니다. | 11.4, 11.5 묶음. 이 개정안의 범위 밖 |
| DV-66 | f | 계약과 계획 v2의 수정 필요 지점을 문서로 고치지 않고 `measurements.md`와 `rpc-p0.md`의 표로 모았습니다. | 이 문서가 그 입력을 계약 개정안으로 모읍니다. 표 자체는 읽지 않았습니다. |

### 9.4 입력 완전성

- 입력 JSON의 `missing_from_clusters`는 비어 있습니다. CI-01부터 CI-66까지 66건이 모두 10개 묶음에 있습니다.
- 이 문서의 5절은 66개 항목 절(`#### CI-xx`)을 가집니다.
- 검증 결과가 있는 항목은 66건이고, 없는 항목은 0건입니다.
- 계약 원문(`data-contract.md`)의 줄 번호는 제안과 검증이 인용한 값입니다. 이 문서는 줄 번호를 다시 검증하지 않았습니다.
