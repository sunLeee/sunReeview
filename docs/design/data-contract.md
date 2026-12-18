# sunReeview 데이터·git 계약 (v2 최종)

상태: v2 최종 계약입니다. 사용자 선택 대기 항목이 있습니다.
작성일: 2026-12-17.
출처: 초안 A(git-native 최소안), 초안 B(엄격한 event sourcing안), 초안 C(운영자·동의 우선안)를 비교해 하나로 확정했습니다.
지위: v2의 모든 절이 따르는 단일 기준입니다. 다른 절과 충돌하면 이 문서를 기준으로 다른 절을 고칩니다.

이 문서는 자체로 완결됩니다. 초안 3개를 읽지 않아도 됩니다.
초안 설명을 옮기지 않았습니다. 고친 계약과 근거 ID만 적었습니다.

## 0. 읽는 법

### 0.1 사용자 선택 대기 표시

| 표시 | 내용 | 이 문서의 처리 |
|---|---|---|
| 선택 완료: 프로필 P | 전송 계층 선택 | 사용자가 2026-12-17에 R에서 P로 바꿨습니다(decisions.md). R은 대안으로 남긴 기록입니다. 구현은 하되 쓰지 않습니다(`relay/*`는 선택 기능). 11절에 둘 다 있습니다. |
| 사용자 선택 대기: 결정 9 | 스케줄러 소유권 | 위임 제안(학습자 소유, SM-2 먼저)을 12절에 반영했습니다. |
| 열린 항목: 결정 11 | 법적 검토 | 삭제 기한, 이력 삭제 의무, 미성년자 규칙을 정하지 않습니다. |
| 열린 항목: 4부 Q4 | `review_comment`, evidence, 교사의 card 단위 suspend | 이름만 예약합니다. 본문 형식에 넣지 않습니다. |
| 위임 변경 알림 | 결정 1의 위임 폴더 구조를 바꿨습니다. | 15.2절에 변경 목록이 있습니다. |

폴더 구조와 이벤트 형식은 P와 R에서 같습니다. 다른 점은 쓰기 경로, 검증기 위치, 공개 범위입니다.

### 0.2 근거 표기

근거가 없는 문장은 "추측입니다:"로 시작합니다. 확인하지 못한 항목은 "미검증"으로 씁니다.

| 표기 | 출처 |
|---|---|
| 결정 N | `docs/design/decisions.md`의 결정 N |
| 위임 N | `delegated-decisions.md`의 결정 N |
| V1:행 | `docs/design/anki-port-plan.md`의 행 번호 |
| H, C, F, M, X, U, R 번호 | `docs/research/plan/v2-triage.json`의 항목 ID |
| R-fork-N, R-git-N, R-prior-N | 같은 triage 파일의 조사 항목 ID |
| AP-cN, AP-mN | `private-repo-flow.json`의 `access-paths` 주장 N, `verify.missed` N번째(1부터) |
| AP-pN | 같은 조사의 `access-paths` pitfalls N번째(1부터) |
| K1-K13 | 이 문서 18.2절의 미검증 번호 |
| S1-S14 | `delegated-decisions.md` 10절의 spike 번호 |
| AM-CN, AM-mN | 같은 파일의 `auto-merge` 주장 N, missed N번째 |
| VA-CN, VA-mN | 같은 파일의 `validator` 주장 N, missed N번째 |
| GA-fN | `r2-research-git-automation.json`의 findings N번째(0부터) |
| OW | `oracle-wheel.json`의 conclusion과 conditions |

### 0.3 직접 읽은 근거와 읽지 않은 근거

직접 읽은 근거는 아래와 같습니다.

- `decisions.md` 전체.
- 계약 초안 A 전체. 초안 B와 C는 저장소, 폴더, 이벤트, 상태 모델, 동의, 전송 계층 절입니다. 두 초안의 나머지 절은 훑지 않았습니다.
- `delegated-decisions.md`의 요약, 결정 5, 7, 9, 10, 11, 12, 통합 spike 목록. 결정 6과 8의 본문은 읽지 않았습니다.
- `private-repo-flow.json`의 claims와 missed 전체.
- `r2-research-git-automation.json`의 findings 10, 11, 14, 15, 18, 19, 21, 22, 25와 `r2-verify-git-automation.json`의 final_recommendation.
- `oracle-wheel.json`의 conclusion.
- `v2-triage.json`의 S03 소유 항목 제목.
- V1의 oracle 관련 줄(790-840, 1304, 1402, 1468).

읽지 않은 근거는 `anki-maps/*.json`, `research-auth.json`, `r2-research-fork-sync.json`, `r2-research-packaging.json`입니다. 이 내용은 `delegated-decisions.md`와 초안의 인용을 통해서만 압니다.
triage 항목의 본문(v2_action)은 제목만 확인했습니다. 항목 번호는 초안이 인용한 대로 썼습니다.

### 0.4 표기 규칙

- 예시의 id, 해시, 시각, FSRS 수치는 형식 설명용 값입니다. oracle로 만든 값이 아닙니다. 미검증입니다.
- 정규식은 Python `re` 문법입니다. `^`와 `$`로 전체 일치를 뜻합니다.
- "계약 값"은 14절의 절차로만 바꿉니다.
- 크기 수치의 "추정"은 손으로 만든 예시 줄에서 어림한 값입니다. 측정하지 않았습니다.

---

## 1. 확정 계약 요약

| ID | 규칙 | 절 |
|---|---|---|
| C-01 | 저장소는 둘입니다. 덱 저장소(교사)와 기록 저장소(운영자)입니다. | 3 |
| C-02 | 기록 저장소에는 `course.json`, `roster.yml`, `learners/<숫자 GitHub id>/`가 있습니다. | 4 |
| C-03 | 학습자 폴더는 `profile.json`과 `events/<장치 id>/<YYYY-MM>[.pN].jsonl`입니다. | 4 |
| C-04 | 경로와 card_key에 Anki guid를 쓰지 않습니다. 소문자 base32 `note_id`를 씁니다. | 4.3 |
| C-05 | 이벤트 id는 `(장치 id, seq)`입니다. 장치 id는 파일 경로에서 얻습니다. | 6.2 |
| C-06 | 정렬 키는 `(ts, 장치 id, seq)`입니다. `ts`는 논리 시계 규칙을 따릅니다. | 6.2 |
| C-07 | 이벤트 종류는 `rev`, `ovr`, `undo`, `cfg` 네 가지입니다. | 6 |
| C-08 | 스케줄을 바꾸는 이벤트는 전체 `after` 객체를 담습니다. 스케줄러를 다시 돌리지 않습니다. | 6.4 |
| C-09 | 상태는 레지스터의 last-writer 값입니다. `reps`, `lapses`, 일일 counter는 이벤트에서 셉니다. | 7 |
| C-10 | `undo`는 보상 이벤트입니다. 취소된 이벤트는 fold에서 빠집니다. undo의 undo는 없습니다. | 6.6 |
| C-11 | 모든 이벤트 필드는 allow-list입니다. 알 수 없는 키는 거부합니다. 자유 텍스트 통로가 없습니다. | 6.1 |
| C-12 | 동의, 동기화 상태, 등록은 `profile.json`에 둡니다. 쓰는 규칙은 `rev` 증가입니다. | 5.3 |
| C-13 | 동기화를 끄면 서버는 이벤트 쓰기를 거부합니다. 끈 동안의 줄은 영구히 전송하지 않습니다. | 10.3 |
| C-14 | 다시 켜면 `sync.epoch`가 오르고 모든 장치가 새 장치 id로 시작합니다. | 10.3 |
| C-15 | 삭제는 roster 표시, 브랜치 삭제, 폴더 삭제 순서입니다. 이력 삭제는 결정 11을 기다립니다. | 10.5 |
| C-16 | 학습자당 장기 브랜치는 `learner/<숫자 id>` 하나입니다. 병합은 merge commit입니다. | 11.1 |
| C-17 | 프로필 P(확정)와 R(대안)은 같은 검증 규칙 V01-V16을 같은 코드로 씁니다. | 11.2 |
| C-18 | `merge=union`에 의존하지 않습니다. 충돌 회피는 장치별 파일이 맡습니다. | 9.7 |
| C-19 | 캐시(SQLite)는 버려도 되는 파생물입니다. 재구축 결과는 장치마다 같아야 합니다. | 8 |
| C-20 | smoke test(S4)는 2026-12-17에 통과했습니다. smoke test 범위 밖의 oracle 의존 항목은 확인 전까지 provisional입니다. 동결 게이트가 있습니다. | 13 |
| C-21 | 기록은 자기 보고입니다. 서명 커밋은 요구하지 않습니다. | 11.2 |

---

## 2. 초안 3개의 점검과 채택

### 2.1 Critique 필수 수정 4가지 점검

비평가 지적(Critique) 중 필수 수정 4가지를 초안마다 점검했습니다.
판정 기준은 두 가지입니다. 지적을 닫았는지, 닫으면서 새 미검증 의존을 만들지 않았는지입니다.

| 필수 수정 | 초안 A | 초안 B | 초안 C | 채택 |
|---|---|---|---|---|
| 1. guid 경로 (H1, F6, R2, R-prior-6) | 닫음. `sha1(guid)` 20자, salt로 충돌 처리. card_key 구분자는 `:`입니다. | 닫음. `sha256(guid)` 16자. 구분자는 `.`입니다. | 일부만 닫음. id 해시에 `deck_id`가 들어갑니다. 노트를 다른 덱으로 옮기면 id가 바뀝니다(H9). | A의 규칙에 B의 해시를 씁니다. guid만 입력하고 구분자는 `-`입니다. |
| 2. event 상태 모델 (H2, X5, 모순 5) | 닫음. 레지스터와 파생 합산입니다. 동시 답변은 늦은 `after`가 이깁니다. | 닫음. 단, 동시 답변을 `step()` 재실행으로 합칩니다. 스케줄러 결정성에 의존합니다. | 닫음. 단, `after`에 `reps`를 저장하고 `b` 포인터로 델타를 맞춥니다. undo와 얽힙니다. | A를 채택합니다. 진단용 `pe` 필드를 더합니다. |
| 3. D1 토폴로지와 탈퇴 (H6, H7, X11) | 닫음. P와 R의 공개 범위, 상태 5종, 탈퇴는 새 장치 id입니다. | 닫음. `consent`, `sync` 이벤트와 `skip` 선언입니다. seq 구멍 예외 규칙이 필요합니다. | 닫음. 상태 6종 기계와 `devices/<id>.json`입니다. | A에 C의 상태 기계를 더합니다. 세 안이 모두 놓친 "다른 장치의 탈퇴 준수"를 `sync.epoch`로 닫습니다. |
| 4. oracle wheel (V1:1402 항목 12) | 부분. OW를 인용했지만 동결 게이트가 없습니다. | 못 닫음. `oracle-wheel.json`을 읽지 않았습니다. | 못 닫음. "직접 관계가 적다"고 읽지 않았습니다. | 13절을 새로 씁니다. |

판정 근거입니다.

- 초안 B의 `step()` 재실행은 FSRS parity에 의존합니다. parity는 증명되지 않았습니다(V1:1035, OW).
- 초안 B의 방식에서는 운영자 도구도 스케줄러 엔진이 있어야 fold합니다. 이 의존은 새 미검증입니다.
- 초안 C의 `b` 델타 규칙은 undo된 이벤트가 기준일 때 별도 처리가 필요합니다. 규칙이 늘어납니다.
- 4번은 세 초안 모두 부분 이하입니다. 계약 값이 Anki 동작에 기대는 곳을 13절에 모았습니다.

### 2.2 항목별 선택

| 항목 | 채택 | 출처 | 이유 | 거부한 안과 이유 |
|---|---|---|---|---|
| 저장소 분리 | 둘로 나눔 | A, B, C 일치 | R(대안)의 학습자는 기록 저장소를 읽지 못합니다(AP-c7, AP-c33). 덱 전달 경로가 따로 필요합니다. | 단일 저장소: 결정 1의 위임 구조입니다. 릴레이에 덱 전달 API를 덧붙여야 하고 미디어가 이력을 키웁니다. |
| 이벤트 줄의 장치 id | 줄에 쓰지 않고 경로에서 얻음 | A | 경로와 줄이 어긋나는 오류 종류가 없습니다. 줄이 약 23 byte 짧습니다(`"dev":"d-k3q7x2m6a4tb",`를 센 값). | B, C: 줄에 `dev`를 넣고 경로와 대조합니다. 검증 규칙이 하나 늘어납니다. |
| 정렬 시계 | `ts` 하나가 논리 시계를 겸함 | A의 단조 규칙에 B의 HLC 아이디어 | 시계가 느린 장치가 순차 사용에서 이기는 문제를 규칙 하나로 막습니다. 필드가 늘지 않습니다. | B의 별도 `lc` 필드: 필드와 검증 규칙(초안 B의 V09)이 늘어납니다. A의 단순 wall-clock: 느린 장치의 나중 답변이 앞선 답변에 집니다. |
| 동시 답변 | 늦은 `after`가 이김, `reps`와 `lapses`는 합산 | A | 접기가 엔진 없이 닫힙니다. 손실은 한 카드의 s와 d뿐입니다. | B의 rebase: 엔진 의존. C의 델타: undo와 얽힘. |
| 동시 답변 빈도 측정 | `pe` 필드 | C의 `forks` 뷰를 단순화 | 빈도를 알아야 rebase가 필요한지 정할 수 있습니다. 줄당 약 28 byte입니다. | A: 측정 수단이 없었습니다. |
| undo | 대상은 `seq`(기본은 같은 장치, `td`가 있으면 같은 학습자의 어느 장치든), 집합 연산, undo의 undo 금지 | A의 집합 연산, B와 C의 금지 | 재정렬 뒤에도 결과가 같습니다. redo는 새 줄로 씁니다. | A의 redo 허용: 되살린 줄이 뒤의 답변과 겹치면 `reps`가 틀립니다. |
| 형제 카드 bury | `rev.bs` 목록과 단일 `bury` 레지스터 | A | 날짜 문자열 하나로 만료가 자동입니다. unbury가 같은 레지스터를 지웁니다. | C의 만료 ms와 4조건: 판정이 복잡합니다. B의 `fx`: 줄이 커집니다. |
| leech 부작용 | `rev.lk` 필드 | B의 `fx`를 축소 | undo가 부작용까지 함께 되돌립니다(M1). | A: 별도 `ovr` 줄이라 undo 뒤 suspend가 남습니다. |
| `cfg` | 키 allow-list와 타입 표 | C | 자유 텍스트 통로가 없습니다(결정 2.2). | A의 임의 키와 1,024 byte 값: 통로가 열려 있습니다. |
| 동의와 등록 | `profile.json` 한 파일 | A | 서버가 현재 상태를 한 파일로 확인합니다. 이력은 git log가 맡습니다. | B의 `consent`, `sync`, `enroll` 이벤트: seq 구멍 예외가 필요합니다. C의 `enr`: 서버가 fold해야 합니다. |
| 장치 목록 | 파일 없음, `events/` 폴더 목록 | A | 쓰는 파일이 하나 줄어듭니다. | B, C의 `devices/<id>.json`: 생성 전용 규칙이 필요합니다. 토큰 해시는 비밀 관리 부담을 만듭니다. |
| 장치 갈림 감지 | 서버 파일이 내 파일의 prefix인지 비교 | A | 추가 비밀이 필요 없습니다. | C의 `token_sha256`: 같은 효과에 보관 부담이 있습니다. |
| 탈퇴 | 서버 거부, 봉인, `epoch` | A, C, 신규 | 다른 장치도 같은 규칙을 따릅니다. | B의 `skip` 선언: seq 구멍을 허용해야 해서 V07이 약해집니다. |
| 삭제 순서 | roster, 브랜치, 폴더 | B | 브랜치가 남으면 다음 병합이 폴더를 되살릴 수 있습니다. 추측입니다: 실험하지 않았습니다. | A의 폴더 먼저. |
| 검증 규칙 | V01-V16 합집합 | A, B, C | 각 안이 하나씩 놓친 규칙이 있었습니다. | 없음. |
| 프로필 P의 쓰기 | REST Git Data API | A | 기록 저장소 전체를 clone하지 않습니다. 학습자 300명이면 `learners/`는 압축 후 연 약 2.6 GB입니다. | 위임 5의 "dulwich push": 전체 clone이 필요합니다. 12.3절에 변경을 알립니다. |
| 병합 | merge commit, head `sha` 고정 | A, B, C 일치 | 장기 브랜치에 squash는 맞지 않습니다(AM-C15). | squash, rebase. |

### 2.3 서로 모순되는 선택의 정리

| 모순 | 결정 | 거부 |
|---|---|---|
| nid 길이 16(B, C) 대 20(A) | 16자(80비트). 충돌은 파일 존재 검사와 salt로 닫습니다. | 20자: 모든 이벤트가 4 byte 커집니다. 이득은 확률 4e-13 대 4e-19입니다. |
| card_key 구분자 `:`(A), `.`(B), `-`(C) | `-` | `:`는 Windows 파일 이름에 쓸 수 없습니다. 로그와 덤프 파일 이름에 쓰일 수 있습니다. `.`은 확장자와 헷갈립니다. |
| 월 파일 접미사 `.pN`(A, B), `-NN`(C) | `.pN` | 효과가 같습니다. 두 안이 같아서 `.pN`으로 정했습니다. |
| `.gitattributes`의 `merge=binary`(A), `-merge`(B), `-diff`(C) | `merge=binary` | 충돌을 표면에 드러내는 내장 드라이버입니다. 서버 병합이 이 속성을 따르는지는 미검증입니다(K5). |
| device id: `d-`+base32(A), base32 16(B), hex 12(C) | `d-`+base32 12자 | 접두사로 import 장치(`i-`)를 구분합니다. |
| 일일 `extend`: 더하기(A), 누적 총량(C) | 누적 총량 | 더하기는 두 장치에서 한쪽을 잃습니다(X4). |
| 동의 항목 `timezone`(A) | `utc_offset` | IANA 이름은 지역을 드러냅니다. 결정 2는 위치를 수집하지 않습니다. 이벤트의 `off`만 보냅니다. |

---

## 3. 저장소 구성

### 3.1 결정: 두 저장소로 분리합니다

| 저장소 | 소유 | 내용 | 가시성 | 쓰는 주체 |
|---|---|---|---|---|
| 덱 저장소 | 교사 | 노트, notetype, preset, 미디어 | P는 공개(확정). R(대안)은 공개 또는 비공개 | 교사 |
| 기록 저장소 | 운영자 | `course.json`, `roster.yml`, `learners/` | P는 공개(확정). R(대안)은 비공개 | P는 검증기. R(대안)은 릴레이 |

분리하는 이유는 세 가지입니다.

1. 비공개 저장소의 write collaborator는 모든 기록을 읽습니다. 개인 계정 소유 저장소에는 읽기 전용 collaborator가 없습니다(AP-c7). 조직 저장소의 읽기 전용 부여는 미검증입니다(AP-c39).
2. R(대안)의 학습자는 기록 저장소에 권한이 없습니다. 덱이 같은 저장소에 있으면 받을 길이 없습니다(AP-c33). P에서는 기록 저장소가 공개라 이 이유가 약해집니다. 그래도 분리를 유지합니다. 3번 이유가 남기 때문입니다.
3. 덱은 읽기 전용 입력이고 기록은 append-only 출력입니다. 미디어가 기록 저장소 이력을 키우지 않습니다(M5, AP-c23).

교사와 운영자가 다른 사람일 수 있습니다. 결정 1은 "교사(운영자)"로 적었습니다.
교사가 운영자의 기록 저장소에 collaborator로 들어가면 모든 학습자 기록을 읽습니다. 이는 D1(기본으로 보임)과 일치합니다.
운영자는 학습자를 collaborator로 추가하지 않습니다(AP-c7).

### 3.2 프로필별 덱 전달

| 항목 | 프로필 P (확정) | 프로필 R (대안) |
|---|---|---|
| 덱 저장소가 공개 | 앱이 인증 없이 HTTPS로 읽기 전용 fetch | 같음 |
| 덱 저장소가 비공개 | 지원하지 않음 | 릴레이가 `GET /v1/deck/<repo>/archive?ref=<sha>`로 tar.gz를 전달 |
| 이유 | 릴레이가 없습니다. 학습자는 읽기 전용 collaborator가 될 수 없습니다(AP-c7). | 릴레이의 설치 토큰이 Contents 읽기 권한을 가집니다(AP-c35). |

설치 토큰으로 비공개 저장소 archive를 받을 수 있는지는 미검증입니다(위임 5의 S2).

덱 동기화 규칙입니다.

1. 앱은 덱 디렉터리를 읽기 전용 mirror로 둡니다. 로컬 편집은 없습니다.
2. 갱신은 fast-forward 또는 `reset --hard`입니다. `git merge`는 쓰지 않습니다(M4).
3. 교사가 force-push하면 앱이 경고하고 원격 tip으로 reset합니다.
4. 이벤트의 `cv`에 체크아웃 commit의 앞 12자리 hex를 씁니다(H9, C3).
5. 오프라인이면 마지막으로 받은 덱을 씁니다. 새 카드는 늘지 않습니다.
6. R(대안)의 비공개 덱 archive에는 이력이 없습니다. `cv`는 릴레이가 알려준 commit sha입니다.

미검증: 큰 덱의 tarball 크기와 전송 시간.

### 3.3 원래 기능 "교사가 덱을 게시하고 학습자 앱이 fork한다"의 변화

| 원래 동작 | 이 계약에서 | 근거 |
|---|---|---|
| 교사가 덱을 GitHub 저장소로 게시 | 유지합니다. 교사는 덱 저장소에 push합니다. | V1 요약 |
| 학습자 앱이 덱 저장소를 fork | 폐지합니다. 앱은 덱을 읽기 전용으로 받습니다. | 결정 1, H6 |
| fork의 `learner-data` 브랜치에 로그 | 기록 저장소 `learners/<id>/`로 바뀝니다. | 결정 1 |
| 교사가 fork 목록으로 학습자 탐색 | 폐지합니다. 명단은 `roster.yml`입니다. | H8, R-fork-6 |
| 교사 앱이 학습자 fork에서 fetch | 폐지합니다. 운영자는 기록 저장소 `main`을 읽습니다. | F12, R-fork-4 |
| 학습자의 fork | P에서만 남습니다. 기록 저장소의 fork가 쓰기 통로입니다. 덱 저장소는 fork하지 않습니다. | 결정 1 후속 |

학습자가 덱을 편집하거나 개인 덱을 만드는 기능은 범위 밖입니다. 첫 릴리스는 학습자 콘텐츠를 읽기 전용으로 둡니다(위임 10).

### 3.4 구성도

텍스트 다이어그램입니다.

```text
정상 경로
[N1 교사] --E1 게시--> [N2 덱 저장소]
[N2 덱 저장소] --E2 읽기 전용으로 받기--> [N3 학습자 앱]
[N3 학습자 앱] --E3 이벤트 전송--> [N4 전송 계층]
[N4 전송 계층] --E4 검증 후 merge commit--> [N5 기록 저장소 main]
[N5 기록 저장소 main] --E5 운영자 읽기--> [N6 운영자 대시보드]
실패 경로
[N4 전송 계층] ..E6 거부 코드..> [N3 학습자 앱]
[N2 덱 저장소] ..E7 오프라인 또는 force-push: 캐시 덱 유지, reset..> [N3 학습자 앱]
노드 6개, 간선 7개 (정상 5, 실패 2)
```

Mermaid 다이어그램입니다.

```mermaid
flowchart LR
  N1["N1 교사"] -->|"E1 게시"| N2["N2 덱 저장소"]
  N2 -->|"E2 읽기 전용으로 받기"| N3["N3 학습자 앱"]
  N3 -->|"E3 이벤트 전송"| N4["N4 전송 계층"]
  N4 -->|"E4 검증 후 merge commit"| N5["N5 기록 저장소 main"]
  N5 -->|"E5 운영자 읽기"| N6["N6 운영자 대시보드"]
  N4 -.->|"E6 거부 코드"| N3
  N2 -.->|"E7 오프라인 또는 force-push: 캐시 덱 유지, reset"| N3
```

---

## 4. 폴더 구조와 이름 규칙

### 4.1 폴더 구조

덱 저장소입니다.

```text
<deck-repo>/
├─ sunreeview.toml                      format_version, deck_repo_id, title, license
├─ aliases.json                         card_key와 note_id 이동 기록
├─ notetypes/<notetype_id>/
│   ├─ notetype.json
│   ├─ style.css
│   └─ templates/<template_id>/{front,back,browser_front,browser_back}.html
├─ presets/<preset_id>.json             교사 권장값
├─ decks/<deck-slug>/
│   ├─ deck.json                        deck_id, name, parent, description, preset
│   └─ notes/<note_id 앞 2자>/<note_id>.json
└─ media/<NFC 소문자 이름>              manifest는 커밋하지 않고 계산
```

기록 저장소입니다.

```text
<records-repo>/
├─ .gitattributes                       * -text, learners/**/*.jsonl merge=binary
├─ course.json                          운영자만 씁니다. 덱 포인터, 한도, 최소 버전
├─ roster.yml                           운영자만 씁니다. 등록 명단
├─ tools/validate.pyz                   검증기 zipapp. `scripts/build_validator_pyz.py`가 만듭니다. 릴레이와 Actions가 같은 코드를 씁니다
├─ erasure-log/<숫자 id>.json           요청 시각과 처리 시각만. 기록 내용 없음
├─ feedback/<숫자 id>/                  예약. 교사에서 학습자 방향. 사용자 결정 대기 (H11)
└─ learners/<숫자 GitHub id>/
    ├─ join.json                        가입 코드 서명. `open` 코스의 첫 PR에만 필요합니다 (V17)
    ├─ profile.json                     동의, 동기화 상태, 등록 덱
    └─ events/<장치 id>/<YYYY-MM>[.pN].jsonl
```

결정 1의 위임 구조와 다른 점은 세 가지입니다.

1. `decks/`가 기록 저장소 밖으로 나갔습니다(3.1절).
2. 월 파일에 `.pN` 롤오버 접미사가 생겼습니다(R-git-11).
3. 학습자 폴더에 `devices/`를 두지 않습니다. 장치 목록은 `events/`의 폴더 목록입니다.

학습자 브랜치 이름은 두 프로필 모두 `learner/<숫자 GitHub id>`입니다. 기록 저장소 `main`에서 갈라집니다. orphan 브랜치는 쓰지 않습니다(R-fork-2).

### 4.2 id 규칙

| 대상 | 형식 | 정규식 | 생성 방법 |
|---|---|---|---|
| github_id | 십진수 | `^[1-9][0-9]{0,15}$` | `GET /user`의 `id`. login은 바뀔 수 있어 쓰지 않습니다(결정 1). |
| note_id | base32 소문자 16자 | `^[a-z2-7]{16}$` | 4.3절 |
| template_id, field_id | hex 8자 | `^[0-9a-f]{8}$` | 첫 import 때 아래 "파생 id의 입력"으로 만들어 notetype JSON에 저장합니다(H9, R11). |
| notetype_id, deck_id, preset_id | base32 소문자 12자 | `^[a-z2-7]{12}$` | 새로 만들 때 `os.urandom(8)`의 앞 60비트. import 때는 아래 "파생 id의 입력"의 해시에서 앞 60비트 |
| deck_slug | 폴더 이름 | `^[a-z0-9][a-z0-9-]{0,62}$` | 교사가 정합니다. 바꿔도 `deck_id`는 그대로입니다. |
| device_id | `d-` + base32 12자 | `^d-[a-z2-7]{12}$` | 설치마다 `os.urandom(8)`의 앞 60비트 |
| import device_id | `i-` + base32 12자 | `^i-[a-z2-7]{12}$` | `sha256("sunreeview/import/v1\0" + apkg 파일 sha256)`의 앞 60비트. sha256은 소문자 hex 64자의 ASCII 바이트입니다. |
| card_key | `<note_id>-t<template_id>` 또는 `<note_id>-c<N>` | 아래 코드 블록 | 계산으로 얻습니다. 저장하지 않습니다. |
| event_id | `<장치 id>:<seq>` | | 줄에 저장하지 않고 계산합니다. |

```text
card_key  ^[a-z2-7]{16}-(t[0-9a-f]{8}|c([1-9][0-9]?|[1-4][0-9]{2}|500))$
bs 항목   ^(t[0-9a-f]{8}|c([1-9][0-9]?|[1-4][0-9]{2}|500))$
```

파생 id의 입력입니다.

- 해시는 모두 sha256이고 입력은 바이트열입니다. 문자열은 정규화 없이 UTF-8로 씁니다.
- 앞 60비트는 다이제스트 앞 8 byte를 소문자 base32로 쓴 문자열의 앞 12자입니다.
- 이름공간 접두사는 `sunreeview/<종류>/v1\0`입니다. `\0`은 NUL 바이트 하나입니다.
- 종류는 `notetype`, `deck`, `preset`, `field`, `template`, `import`입니다. note_id는 4.3절 규칙을 따릅니다.
- notetype_id, deck_id, preset_id는 `sha256(접두사 + 원본 키)`에서 얻습니다. 원본 키는 importer가 정한 UTF-8 문자열입니다.
- field_id와 template_id는 `sha256(접두사 + notetype_key + 꼬리)`의 앞 4 byte를 hex로 씁니다.
- 추측입니다: notetype_key는 해당 notetype의 notetype_id 문자열입니다. 시험 벡터가 이 형식을 씁니다.
- 원본에 config id가 있으면 꼬리는 `\0config\0<id>`입니다. id는 십진 ASCII입니다.
- config id가 없으면 꼬리는 `\0ord\0<n>\0name\0<이름>`입니다. n은 0부터 세는 순서입니다.
- 같은 notetype의 같은 종류(필드끼리, 템플릿끼리) 안에서 id가 겹치면 꼬리 뒤에 `\0salt\0<s>`를 붙입니다. s를 1부터 올려 처음 비는 id를 씁니다.
- 필드와 템플릿은 각각 순서대로 처리하고 같은 종류에서 이미 배정한 id와만 겹침을 봅니다.
- 한 번 만든 id는 notetype JSON에 저장합니다. 이름을 바꿔도 저장된 id를 씁니다.
- 고정 벡터입니다. notetype_key `k7m2pq4xw3ra`의 첫 필드 `Front`(ord 0, config id 없음)는 `36f3da43`입니다.
- 고정 벡터입니다. apkg sha256이 `sha256(b"x")`의 hex이면 import device id는 `i-wi5sjqlxzhbr`입니다.

규칙입니다.

- 구분자 `-`는 note_id와 template_id에 나올 수 없습니다. `split("-", 1)`로 모호함 없이 파싱합니다.
- 일반 노트는 `-t` 뒤에 template_id를 씁니다. cloze는 `-c` 뒤에 번호 N(1-500)을 씁니다.
- Anki의 cloze ord는 N-1입니다(R15).
- Anki는 cloze ord를 499로 제한합니다(`rslib/src/notetype/cardgen.rs:169`). 번호 500 이상은 모두 ord 499(c500) 카드입니다.
- importer는 501 이상의 cloze 번호를 `c500`으로 합치고 경고합니다. 번호 500 자체는 정상 번호이므로 경고하지 않습니다.
- cloze 번호는 노트 내용에서 정해집니다. 번호가 바뀌면 기록이 다른 카드를 가리킬 수 있습니다(X7, R6).
- 완화책은 orphan 보고서와 `aliases.json`입니다(4.4절).
- card_key를 쓰는 이유는 id 충돌이 아닙니다. cloze와 template의 ord에서 독립하기 위해서입니다. fork 사이 id 충돌은 미검증입니다(U13).

경로 규칙입니다.

1. 정규식으로 정하는 경로의 모든 구성 요소는 소문자 ASCII입니다. `decks/<deck-slug>/`, `notetypes/<id>/`, `presets/<id>.json`, `learners/<id>/`가 그 경로입니다.
   - `media/` 이름은 예외입니다. NFC 소문자이고 비 ASCII 문자를 허용합니다(규칙 4).
   - 덱 저장소에서 4.1절 목록에 없는 루트 파일(`LICENSE`, `README.md`)은 소문자를 강제하지 않습니다.
   - 기록 저장소는 학습자 폴더 밖의 경로를 V01이 거부합니다.
   - 대소문자만 다른 파일 경로는 규칙 2가 거부합니다.
2. 정규식이 소문자만 허용하므로 V01을 통과한 경로에는 대소문자 중복이 생길 수 없습니다. 검증기는 방어용으로 한 번 더 검사합니다(M9).
   - 검사 범위는 한 제출의 변경 집합 전체입니다. 기준 트리와는 비교하지 않습니다.
   - 비교 문자열은 NFC, casefold, NFC 순서로 만듭니다. NFC와 NFD 표기는 같은 이름입니다.
   - 파일과 같은 이름(대소문자 무시)의 폴더도 충돌입니다.
   - 폴더끼리만 대소문자가 다르면 그 안의 파일 경로가 겹칠 때만 잡습니다.
   - 덱 저장소 점검(`check_tree`)은 작업 트리의 모든 파일에 같은 검사를 합니다.
3. 덱 저장소의 모든 경로 구성 요소에 Windows 예약 이름(`con`, `prn`, `aux`, `nul`, `com0`-`com9`, `lpt0`-`lpt9`)을 쓰지 않습니다.
   - 확장자가 있어도 거부합니다. `con.txt`가 그 예입니다.
   - 비교는 첫 `.` 앞부분만 봅니다. NFKC로 바꾸고 끝의 공백을 지운 뒤 casefold합니다.
   - 추측입니다: `com0`과 `lpt0`은 Windows 버전에 따라 예약이 아닐 수 있습니다. 확인하지 않았고 미리 막습니다.
   - 이 검사는 deck_slug와 덱 저장소의 모든 경로에 적용됩니다. `check_tree`도 같은 검사를 합니다.
   - `media/` 이름이 예약 이름이면 접미사를 붙입니다(규칙 4). 접미사를 붙인 최종 이름이 이 검사를 통과해야 합니다.
   - 학습자 변경 집합은 V01의 정규식이 막으므로 이 검사를 따로 하지 않습니다.
   - 다음도 거부합니다. 제어 문자, `\ : * ? " < > |`, `.`이나 공백으로 끝나는 이름입니다.
   - 또한 NFC가 아닌 경로, 255 byte를 넘는 구성 요소를 거부합니다.
   - `.git`과 `git~1`도 거부합니다. 보이지 않는 서식 문자를 빼고 NFKC와 casefold로 비교합니다.
   - `check_tree`는 저장소 최상위의 `.git` 폴더 자체는 건너뜁니다.
4. `media/` 이름은 NFC로 정규화하고 소문자로 바꿉니다. 120 byte 이하입니다(M9, C12).
   - 정규화한 이름이 같고 내용이 다른 파일이 둘 이상이면 모두 `stem-<sha1 앞 8자>.ext`로 바꿉니다.
   - sha1은 파일 내용 바이트의 hex이고 앞 8자를 씁니다. 이름은 해시에 넣지 않습니다.
   - 충돌한 파일 모두에 접미사를 붙입니다. 그래서 입력 순서가 결과를 바꾸지 않습니다.
   - 정규화한 이름과 내용이 모두 같으면 한 파일입니다.
   - 정규화하기 전 원본 이름이 글자 그대로 같고 내용이 다른 파일이 둘 들어오면 오류입니다.
   - 정규화한 이름이 120 byte를 넘거나 Windows 예약 이름이면 충돌이 없어도 접미사를 붙입니다.
   - 접미사를 붙인 이름이 120 byte를 넘으면 stem을 UTF-8 문자 경계에서 자릅니다. 끝의 `.`과 공백을 지웁니다.
   - stem이 비면 `media`를 씁니다. 확장자는 마지막 `.` 뒤이고 앞부분이 비면 확장자가 없는 이름입니다.
   - 확장자가 길어 stem을 줄여도 120 byte를 넘으면 오류입니다.
   - 접미사를 붙인 이름이 다른 내용과 다시 겹치면 오류입니다.
5. `..`, 절대 경로, 심볼릭 링크는 거부합니다.
6. 추측입니다: Windows 예약 이름 목록은 일반 지식이고 이번에 소스로 확인하지 않았습니다.

### 4.3 note_id 생성, 충돌, guid 저장 위치

Anki guid의 문자 집합에는 `/ : < > ? * | .`가 있습니다. 대소문자를 구분합니다(H1, R2).
그래서 guid는 경로, card_key, 이벤트에 들어가지 않습니다(결정 4).

```python
def note_id(guid: str, salt: int = 0) -> str:
    raw = b"sunreeview/note/v1\0" + guid.encode("utf-8")
    if salt:
        raw += b"\0" + str(salt).encode("ascii")
    digest = hashlib.sha256(raw).digest()[:10]  # 10 byte = 80비트
    return base64.b32encode(digest).decode("ascii").lower()  # 16자, 패딩 없음
```

규칙입니다.

1. guid는 정규화 없이 UTF-8 바이트 그대로 해시합니다. `AbC`와 `abc`는 다른 id가 됩니다(R2).
2. 입력은 guid뿐입니다. `deck_id`를 넣지 않습니다. 노트를 다른 덱으로 옮겨도 id와 기록이 그대로입니다(H9).
3. 새 노트의 guid는 Anki 방식(base91 무작위 u64)으로 만들고 note_id는 그 guid에서 계산합니다. 규칙이 하나입니다.
4. guid 원문은 노트 JSON의 `anki_guid` 필드에만 둡니다(R-prior-6).
5. 충돌 확률은 n²/2^81입니다. 노트 100만 개에서 약 4×10^-13입니다. 계산입니다.

충돌 처리입니다.

| 상황 | 처리 |
|---|---|
| 같은 guid, 같은 notetype의 파일이 이미 있음 | 같은 노트입니다. 갱신 여부는 re-import 정책(S02, R7, H9)이 정합니다. |
| 같은 guid인데 notetype이 다름 | `salt`를 1부터 올려 처음 비는 id를 씁니다. Anki도 이 경우를 충돌로 기록합니다(R7). |
| 다른 guid인데 같은 note_id | 기존 파일의 `anki_guid`를 비교합니다. 다르면 `salt`를 올립니다. |
| guid가 빈 문자열, 255 byte 초과, 잘못된 UTF-8 | importer가 새 guid를 만들고 경고합니다. 이 노트는 재import에서 같은 노트로 인식되지 않습니다. |
| 같은 apkg를 다시 import | 결정적 id라서 같은 경로에 같은 파일이 생깁니다. 중복이 없습니다. |

추측입니다: 255 byte는 안전 상한이며 Anki의 한도와 같은지 확인하지 않았습니다.

노트 JSON 예시입니다. note_id는 이 guid의 실제 해시가 아닙니다.

```json
{
  "format_version": 1,
  "note_id": "e4ajq7ngxz5k2mrw",
  "anki_guid": "Qx:/ab.C<d>",
  "notetype": "k7m2pq4xw3ra",
  "pos": 1024,
  "fields": {
    "1a2b3c4d": "TCP 3-way handshake의 첫 번째 패킷은?",
    "5e6f7a8b": "SYN"
  },
  "tags": ["network", "tcp"]
}
```

노트 파일 규칙입니다.

- 키는 정렬합니다. 정렬은 Unicode 코드 포인트 순서입니다. 최상위 키와 `fields`의 field_id에 적용합니다.
- 저장 순서는 `anki_guid`, `fields`, `format_version`, `note_id`, `notetype`, `pos`, `tags`입니다. 위 예시는 읽기 쉬운 순서이고 저장 형식이 아닙니다.
- 필드 값은 한 줄 문자열입니다. 줄바꿈은 `\n`으로 이스케이프합니다(X21).
- `tags`는 중복을 없애고 코드 포인트 순서로 정렬합니다. 대소문자를 구분합니다.
- `tags`는 한 줄 배열로 씁니다. 요소 사이는 `, `입니다. 빈 배열은 `[]`입니다.
- 빈 태그와 유니코드 공백 문자(정규식 `\s`)가 든 태그는 거부합니다.
- 본문은 들여쓰기 2칸, LF, 끝의 줄바꿈 하나입니다. `fields`는 항목마다 한 줄입니다.
- 문자열은 JSON 규칙으로 씁니다. 비 ASCII 문자는 이스케이프하지 않습니다. 따옴표, 역슬래시, U+0000-U+001F만 이스케이프합니다.
- 읽을 때는 정렬되지 않은 `tags`도 받아들입니다. 다시 쓸 때 정렬하고 중복을 합칩니다.
- `mod`, `usn`, `sfld`, `csum`은 저장하지 않고 다시 계산합니다.
- 노트가 속한 덱은 경로가 정합니다. 노트를 옮기면 파일이 이동하지만 note_id와 기록은 그대로입니다.
- "충돌 0건"은 약속하지 않습니다. 두 교사가 같은 필드를 고치면 충돌합니다. `sunreeview doctor`(제안)가 충돌 표식을 찾습니다(M6).
- 예약 필드 이름은 `evidence`입니다. Q4의 답 전에는 쓰지 않습니다(C9).
- 한 폴더의 파일 수는 앞 2자 shard로 줄입니다. shard는 32×32=1,024개입니다. Contents API는 폴더당 1,000개까지 읽습니다(R-prior-4). 따라서 shard 폴더가 모두 차면 `notes/` 목록이 이 한도를 넘습니다.

### 4.4 aliases.json

콘텐츠가 바뀌면 card_key가 기록과 어긋납니다. change-notetype과 cloze 번호 재매김이 그 경우입니다(R6, X7).

```json
{
  "format_version": 1,
  "cards": {"e4ajq7ngxz5k2mrw-c2": "e4ajq7ngxz5k2mrw-c3"},
  "notes": {"old5note5id5xxxx": "e4ajq7ngxz5k2mrw"}
}
```

- 재구축이 alias를 따라 이벤트의 card_key를 해석합니다. 이벤트 파일은 고치지 않습니다.
- 해석은 한 걸음씩 합니다. 걸음마다 `cards`에 같은 키가 있으면 그 값으로 바꿉니다.
- `cards`에 없으면 note_id 부분을 `notes`에서 찾아 바꿉니다. `-t`와 `-c` 접미사는 그대로입니다.
- 둘 다 없으면 멈춥니다. 같은 키에는 카드 항목이 노트 항목보다 먼저입니다.
- 사슬 깊이는 걸음 수이고 8 이하입니다. 카드 걸음과 노트 걸음을 합쳐 셉니다.
- 아홉 번째 걸음은 오류입니다. 이미 거친 키로 돌아오는 순환도 오류입니다.
- 노트를 대상으로 하는 이벤트는 `notes`만 같은 걸음 규칙으로 따릅니다.
- `bs` 항목의 형제 card_key도 같은 규칙으로 해석합니다.
- `aliases.json`을 읽을 때 `cards`와 `notes`의 모든 항목 키에서 해석을 시험합니다. 오류가 있으면 파일 전체를 거부합니다.
- 항목 키가 아닌 card_key가 노트 alias를 거쳐 8걸음을 넘으면 읽을 때는 통과하고 해석할 때 오류입니다.
- 예시입니다. `notes`가 `A`에서 `B`로, `cards`가 `A-c2`에서 `A-c3`으로 가면 `A-c2`는 `B-c3`이 됩니다.
- 교사 도구(change-notetype, split, merge)가 항목을 기록합니다. 도구 구현은 S02의 몫입니다(H9).
- 추측입니다: 도구 없이 손으로 번호를 바꾸면 alias가 빠집니다. orphan 보고서가 이를 잡습니다.

### 4.5 `.gitattributes`

```gitattributes
* -text
learners/**/*.jsonl merge=binary
```

- `* -text`는 줄바꿈 변환을 끕니다. Windows autocrlf가 JSONL 바이트와 offset을 바꾸지 못합니다(M4, U4).
- `merge=binary`는 같은 파일을 양쪽이 고치면 조용히 합치지 않고 충돌을 냅니다.
- 이 속성을 서버 병합과 dulwich가 따르는지는 미검증입니다(U4, K5).
- `merge=union`은 쓰지 않습니다. 9.7절에 이유가 있습니다.

---

## 5. 파일 형식

### 5.1 `course.json`

운영자만 씁니다. 검증기는 항상 기본 브랜치(`main`)의 이 파일을 읽습니다. 학습자 브랜치나 PR의 사본은 읽지 않습니다(AP-c19, VA-C7).

```json
{
  "format_version": 1,
  "course_id": "c7q2m4x5ab3k",
  "title": "예시 과정",
  "transport": "unset",
  "relay_url": null,
  "records_repo": null,
  "deck_repos": [
    {"url": "https://github.com/teacher/cs-basics.git", "visibility": "public", "ref": "main"}
  ],
  "enrollment_mode": "pending",
  "join_public_key": null,
  "v_max": 1,
  "min_app": "0.1.0",
  "min_consent": "2026-12-a",
  "stale_days": 7,
  "merge_interval_s": 3600,
  "limits": {
    "line_bytes": 4096,
    "part_bytes": 524288,
    "profile_bytes": 4096,
    "devices": 32,
    "submit_lines": 10000,
    "submit_bytes": 4194304,
    "learner_bytes": 134217728,
    "pending_bytes": 262144,
    "ts_future_ms": 600000
  },
  "retention": {"erasure_sla_days": null, "history_purge": "undecided"}
}
```

| 필드 | 값 | 설명 |
|---|---|---|
| `transport` | `unset`, `relay`, `pr` | `unset`은 전송 설정 전의 초기값입니다. `pr`은 P(확정, 2026-12-17)입니다. `relay`는 R(대안으로 남긴 기록)입니다. |
| `relay_url`, `records_repo` | 문자열 또는 null | `relay`이면 `relay_url`만, `pr`이면 `records_repo`(`owner/name`)만 씁니다. |
| `enrollment_mode` | `pending`, `closed`, `open` | roster에 없는 id를 브랜치에만 받을지(`pending`), 거부할지(`closed`), 가입 코드로 자동 등록할지(`open`)입니다. `pending`은 결정 3.3의 수동 승인입니다. `open`은 2026-12-18 결정입니다. |
| `join_public_key` | 64자리 소문자 16진수 또는 null | 2026-12-18 결정. 가입 코드에서 유도한 Ed25519 공개 키입니다. 공개 정보이고 비밀이 아닙니다. `open`이면 필수입니다. 이 키가 없는 옛 `course.json`은 null로 읽습니다. |
| `min_consent` | `YYYY-MM-x` | `^[0-9]{4}-[0-9]{2}-[a-z]$`. 문자열 사전순으로 비교합니다. |
| `stale_days` | 정수 | 운영자 화면에서 "알 수 없음"으로 바꾸는 기준입니다. 추측입니다: 7은 근거 없는 값입니다. |
| `limits` | 객체 | 수치는 모두 추측입니다. 실측하지 않았습니다. 운영자가 바꿉니다. |
| `retention` | 객체 | 결정 11 전까지 비워 둡니다. 키는 `erasure_sla_days`와 `history_purge`입니다. |

값 규칙입니다. 검증기와 앱은 아래 규칙으로 `course.json`을 읽고, 하나라도 어기면 파일 전체를 거부합니다. 알 수 없는 키만 14.2절을 따릅니다.
`format_version`이 다르면 `E_FORMAT`이고, 나머지 위반은 `E_SCHEMA`입니다. 이 코드는 파서의 오류 분류입니다. 제출 거부 코드는 11.3절이 정합니다.
파일은 BOM 없는 UTF-8입니다. 중복 키와 NaN은 거부합니다.

| 필드 | 규칙 |
|---|---|
| `course_id` | `^[a-z2-7]{12}$`입니다. 4.2절의 deck_id와 같은 형식입니다. |
| `title` | 비어 있지 않은 문자열입니다. |
| `relay_url` | `transport`가 `relay`이면 필수인 https URL입니다. 그 밖에는 null입니다. |
| `records_repo` | `transport`가 `pr`이면 필수입니다. `^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$`이고 `..`가 없습니다. 그 밖에는 null입니다. |
| `deck_repos` | 객체 목록입니다. 빈 목록도 허용합니다. 객체마다 `url`, `visibility`, `ref`가 모두 필요합니다. |
| `deck_repos[].url` | https URL입니다. 호스트가 있어야 합니다. 비어 있지 않은 사용자 이름이나 비밀번호, 공백, 제어 문자는 거부합니다. 경로와 query는 검사하지 않습니다. |
| `deck_repos[].visibility` | `public` 또는 `private`입니다. 3.1절의 덱 저장소 가시성과 같습니다. |
| `deck_repos[].ref` | `^[A-Za-z0-9._/-]{1,200}$`입니다. `..`를 포함하거나 `/` 또는 `-`로 시작하면 거부합니다. |
| `min_app` | `^[0-9]+\.[0-9]+\.[0-9]+$`입니다. |
| `v_max`, `stale_days`, `merge_interval_s` | 양의 정수입니다. |
| `limits` | 아래 9개 키가 모두 필수인 객체입니다. 값은 양의 정수입니다. |
| `retention.erasure_sla_days` | null 또는 양의 정수입니다. |
| `retention.history_purge` | `^[a-z_]{1,32}$`입니다. 지금 정의한 값은 `undecided`뿐입니다. 나머지 값은 결정 11이 정합니다. |

- 양의 정수는 1 이상 2^53-1 이하입니다. 불리언과 문자열은 받지 않습니다.
- `transport`가 `unset`이면 `relay_url`과 `records_repo`가 모두 null입니다.
- `relay`이면 `records_repo`가 null이고, `pr`이면 `relay_url`이 null입니다.
- 알 수 없는 키는 14.2절을 따릅니다.
- git ref 이름 규칙 전체는 검사하지 않습니다. `//`, 끝의 `/`, `.lock`이 그 예입니다. 미검증입니다: fetch가 이를 거부하는지 확인하지 못했습니다.
- `pr`에서 `private` 덱은 3.2절이 지원하지 않습니다. 이 조합은 검사하지 않습니다.

`limits` 키와 11.3절 한도의 대응입니다.

| 키 | 11.3절 한도 |
|---|---|
| `line_bytes` | 줄 |
| `part_bytes` | 이벤트 part 파일 |
| `profile_bytes` | `profile.json` |
| `devices` | 학습자당 장치 수 |
| `submit_lines`, `submit_bytes` | 한 번의 제출 |
| `learner_bytes` | 학습자 폴더 총량 |
| `pending_bytes` | 승인 대기 학습자의 브랜치 |
| `ts_future_ms` | `ts` 상한(V08) |

### 5.2 `roster.yml`

운영자만 고칩니다(결정 1, 결정 3). 학습자 식별 기준은 숫자 id입니다(H8, C7).

```yaml
format_version: 1
learners:
  - github_id: 1234567
    enrolled: 2026-12-17
    status: active        # active, paused, erased
  - github_id: 7654321
    enrolled: 2026-12-18
    status: erased
    erased_at: 2026-12-20
```

| `status` | 뜻 | 검증기 동작 |
|---|---|---|
| `active` | 자동 병합 대상 | 검증 후 `main`에 병합 |
| (명단에 없음) | 승인 대기 | `enrollment_mode`가 `pending`이면 브랜치에만 쓰고 병합하지 않음. `closed`이면 거부. `open`이면 `join.json` 서명을 확인하고(V17) 맞으면 검증기가 이 파일에 `active` 항목을 덧붙인 뒤 병합합니다(2026-12-18 결정) |
| `paused` | 운영자가 임시로 막음 | 거부(`E_ROSTER`) |
| `erased` | 삭제 완료. id를 남김 | 거부(`E_ERASED`). 삭제된 학습자의 오래된 로컬 데이터가 다시 올라오는 것을 막습니다. |

- 등록 시각의 출처는 `enrolled`와 `profile.json`의 `enrolled_decks[].at`입니다(M16, C7).
- 역할은 저장소 상대입니다. 운영자는 기록 저장소의 소유자이고 학습자는 숫자 id입니다. 별도 user 테이블이 없습니다(C11).
- 숫자 id가 불변이고 재사용되지 않는다는 보장은 문서에서 확인하지 못했습니다(VA-C34). 미검증입니다.

`roster.yml` 문법입니다. 허용하는 YAML은 아래 부분집합뿐입니다. 이 밖의 입력은 오류이고, 검증기는 모든 제출을 거부합니다(fail-closed).
파서 오류 분류는 `format_version` 불일치가 `E_FORMAT`이고 나머지가 `E_SCHEMA`입니다. 제출 거부 코드는 11.3절에 없습니다. 미검증입니다: 검증기 구현이 아직 없습니다.

- 파일은 BOM 없는 UTF-8입니다. CR과 탭을 쓰지 않습니다. 끝의 LF는 선택입니다.
- 주석은 `#`로 시작합니다. `#`는 줄 처음이나 공백 뒤에 씁니다. 빈 줄을 허용합니다.
- 최상위 키는 `format_version`과 `learners`뿐이고 각각 한 번만 씁니다. 순서는 자유입니다.
- `format_version: 1`입니다. 다른 값은 `E_FORMAT`입니다.
- `learners`는 `[]`이거나, 콜론 뒤에 블록 목록을 씁니다. 목록이 비어도 됩니다.
- 항목은 `- `로 시작하고 대시 뒤 공백은 하나입니다. 모든 대시의 들여쓰기가 같아야 합니다.
- 항목의 나머지 키는 대시보다 2칸 깊게 씁니다. 들여쓰기는 공백만 씁니다.
- 항목 키는 `github_id`, `enrolled`, `status`, `erased_at`뿐입니다. 순서는 자유이고 중복은 오류입니다.
- 값은 따옴표 없는 한 줄 스칼라입니다. 따옴표, 앵커, 태그, 흐름 문법, 여러 줄 스칼라는 값 검사에서 걸러집니다.
- `github_id`는 4.2절의 정규식을 따릅니다. 같은 id를 두 번 쓰면 오류입니다.
- `enrolled`와 `erased_at`은 달력에 있는 `YYYY-MM-DD`입니다. 둘의 선후는 검사하지 않습니다.
- `status`는 소문자 `active`, `paused`, `erased` 중 하나입니다.
- `enrolled`와 `status`는 필수입니다. `erased_at`은 선택이고 어떤 `status`에서도 허용합니다. 판정은 `status`만 봅니다.
- 문서 구분자(`---`), 여러 문서, 앵커, 별칭, 태그는 쓰지 않습니다.
- 알 수 없는 키는 항상 오류입니다. 관대 모드가 없습니다(14.2절).
- 미검증입니다: U+00A0 같은 유니코드 공백만 있는 줄은 빈 줄로 읽고, 값 끝의 유니코드 공백은 버립니다.

도구가 파일을 다시 쓰면 주석이 사라집니다. 정식 형태는 `format_version`, `learners:`, 2칸 들여쓰기의 `- github_id` 순서입니다.
항목 키는 `github_id`, `enrolled`, `status`, `erased_at` 순서로 씁니다. 삭제 뒤 `active`로 되돌리면 도구가 `erased_at`을 지웁니다(10.5절).
다른 YAML 도구가 다시 쓴 파일은 거부될 수 있습니다. 미검증입니다: 실제 YAML 파서와 결과를 비교하지 않았습니다.

### 5.3 `learners/<id>/profile.json`

동의, 동기화 상태, 등록 덱만 담습니다. 장치 목록과 설정은 넣지 않습니다(X10, M3).

```json
{
  "format_version": 1,
  "github_id": 1234567,
  "login_alias": "octocat",
  "created_at": "2026-12-17T01:23:45Z",
  "consent": {
    "version": "2026-12-a",
    "at": "2026-12-17T01:24:10Z",
    "items": ["card_id", "rating", "timestamp", "duration", "sched_state", "device_id", "utc_offset", "app_version", "deck_version"]
  },
  "sync": {"enabled": true, "epoch": 1, "at": "2026-12-17T01:24:10Z"},
  "enrolled_decks": [{"deck": "m5xk2r7tq3ab", "at": "2026-12-17T01:30:00Z"}],
  "rev": 2,
  "updated_at": "2026-12-17T01:30:00Z"
}
```

| 필드 | 타입 | 규칙 |
|---|---|---|
| `format_version` | int | 기록 저장소 형식 버전. 지금은 1입니다. |
| `github_id` | int | 폴더 이름과 같아야 합니다. |
| `login_alias` | str | `^[A-Za-z0-9-]{1,39}$`. 바뀔 수 있는 별칭입니다. 검증에 쓰지 않습니다. 화면에 낼 때 이스케이프합니다. |
| `consent.version` | str | `course.json`의 `min_consent` 이상이어야 합니다. |
| `consent.items` | list | 아래 표의 어휘만 허용합니다. 중복은 `E_SCHEMA`입니다. 읽는 쪽은 어휘 안의 부분집합도 받고 표 순서로 맞춥니다. 쓰는 앱은 아홉 항목을 모두 표 순서로 씁니다. 이벤트는 아홉 항목이 모두 있을 때만 받습니다(V13). |
| `sync.enabled` | bool | false이면 서버가 이벤트 쓰기를 거부합니다. |
| `sync.epoch` | int | 앱은 다시 켤 때 1 올립니다. 서버는 저장된 값보다 줄어든 값을 거부합니다. 저장된 `sync.enabled`가 false이고 새 값이 true이면 epoch는 저장된 값보다 커야 합니다. 서버는 오프라인 끄기와 켜기를 볼 수 없으므로 그 밖의 증가도 받습니다. 첫 제출은 1 이상입니다. 동의 뒤 오프라인에서 끄고 켠 학습자는 2 이상일 수 있습니다. |
| `enrolled_decks` | list | `[{deck, at}]`. `deck`은 deck_id. 64개 이하 |
| `rev` | int | 쓸 때마다 저장된 값보다 커야 합니다. |

`consent.items` 어휘입니다.

| 항목 | 이벤트에서 나오는 곳 |
|---|---|
| `card_id` | `rev.card`, `ovr.tgt` |
| `rating` | `rev.rating` |
| `timestamp` | `ts`, `day` |
| `duration` | `rev.ms` |
| `sched_state` | `after`, `sched` |
| `device_id` | 경로의 장치 id |
| `utc_offset` | `off` |
| `app_version` | `cfg app` |
| `deck_version` | `rev.cv` |

결정 2의 수집 목록(카드 id, 복습 평가, 시각, 소요 시간, 스케줄러 상태, 장치 id)에 세 항목을 더했습니다. `utc_offset`, `app_version`, `deck_version`입니다.
`day`와 `off`, 형식 협상, `cv`에 필요합니다(M8, H9). 사용자에게 알립니다.
수집하지 않는 항목은 카드 본문 수정, 자유 입력 텍스트, IP, 장치 이름, 위치, IANA 시간대 이름입니다.

쓰기 규칙입니다.

1. 파일은 드물게 바뀝니다. 동의, 등록, 동기화 켜고 끄기, login 변경 때만 씁니다.
2. 두 장치가 동시에 고치면 `rev`가 큰 쪽이 이깁니다. 같으면 `updated_at`이 늦은 쪽, 그래도 같으면 바이트 sha256이 큰 쪽입니다.
3. 서버는 `rev`가 저장된 값보다 클 때만 받습니다. 아니면 `E_STALE`입니다.
4. 파일에 자유 텍스트가 없습니다(결정 2.2).

---

## 6. 이벤트 스키마

### 6.1 줄 형식

1. 파일은 UTF-8, BOM 없음, LF 줄바꿈입니다.
2. 한 줄이 JSON 객체 하나입니다. 줄은 끝의 LF를 포함해 4,096 byte 이하입니다. 기본값이고 `limits.line_bytes`로 바뀝니다(11.3절).
   - 기본값에서 본문은 4,095 byte 이하입니다. LF가 없는 입력도 LF를 더해 셉니다.
   - 한도를 넘으면 줄 검사 중 가장 먼저 `E_SIZE`로 거부합니다. `E_SCHEMA`가 아닙니다.
   - 쓰는 쪽도 같은 한도를 지킵니다. 넘는 줄은 쓰지 않습니다.
3. 쓰는 쪽은 `ensure_ascii=False`, 구분자 `(",", ":")`로 직렬화합니다. 키 순서는 표의 순서입니다. 중첩 객체도 표의 순서입니다. `val`은 tag가 `n`, `on`, sched가 `why`, `rc`, extend가 `new`, `rev`입니다. `after`는 6.4절 표 순서입니다.
4. 읽는 쪽은 키 순서에 의존하지 않습니다. 중복 비교는 키를 정렬한 정규형으로 합니다.
5. 줄은 한 번 쓰면 바꾸지 않습니다. append-only입니다(결정 3).
6. 줄 끝 LF가 없는 마지막 조각은 "잘린 줄"입니다. 읽는 쪽은 무시합니다. 쓰는 쪽은 append 전에 잘라냅니다. 이미 전송한 바이트는 건드리지 않습니다(M3).
7. NaN, Infinity, 중복 키, 깊이 4 초과 중첩은 `E_SCHEMA`로 거부합니다.
   - 깊이는 최상위 객체를 1로 셉니다. 객체와 배열이 깊이를 1씩 늘립니다. 스칼라는 늘리지 않습니다.
   - 지금의 유효한 줄은 깊이 2를 넘지 않습니다.
   - 관대 파서도 버릴 키를 포함해 같은 한도를 지킵니다.
8. 부동소수는 소수점 아래 6자리로 반올림하고 지수 없이 씁니다. 읽는 쪽도 같은 반올림을 합니다.
   - 6자리를 넘는 입력은 오류가 아닙니다. 반올림한 값이 줄의 값입니다. 지수 표기 입력(`1e-7`)도 float 칸에서는 받습니다.
   - 반올림은 double의 정확한 값 기준이고 동률이면 짝수 쪽입니다. Python `round(x, 6)`과 같습니다.
   - 필드의 값 범위(예: 0.70-0.99)는 반올림 뒤에 검사합니다.
   - float은 반올림 전 입력의 절댓값이 1e9 이하여야 합니다. 넘으면 `E_SCHEMA`입니다.
   - `-0.0`은 `0.0`으로 씁니다. `1e-06`이 아니라 `0.000001`로 씁니다.
   - float 칸에 정수가 오면 읽을 때 float로 바꿉니다. 쓸 때는 `2.0`처럼 소수점을 붙입니다.
   - 정수 칸에 float 형태(`4.0`, `4e0`)가 오면 `E_SCHEMA`입니다. 정수는 ±(2^53 - 1) 안이어야 합니다.
9. 파서는 엄격 파서와 관대 파서 두 가지입니다.
   - 엄격 파서는 검증기와 서버가 씁니다. 알 수 없는 키가 있으면 `E_SCHEMA`로 거부합니다. 이 규칙이 자유 텍스트 비수집을 구조로 강제합니다(결정 2.2).
   - 관대 파서는 앱이 저장된 줄을 읽을 때 씁니다(14.2절). 아는 `v`의 줄에서 알 수 없는 키를 버립니다.
   - 관대 파서는 알 수 없는 `ovr` op, `cfg` 키, `k`의 줄을 건너뛰고 개수를 셉니다(8.3절 7항). `k`는 ASCII 영숫자 1-16자일 때만 건너뜁니다.
   - 관대 파서도 `v`가 앱이 아는 가장 큰 `v`보다 크면 `E_FORMAT`으로 멈춥니다.
   - 관대 파서도 필수 키, 열거값, 형식, 크기, 깊이, 중복 키 규칙을 지킵니다. 건너뛴 줄도 `v`, `seq`, `ts`는 검증합니다.
10. 문자열 값은 표에 적은 정규식이나 열거값만 허용합니다. 임의 문자열 필드는 없습니다.

### 6.2 공통 필드, 식별, 정렬

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `v` | int | 예 | 이벤트 스키마 major. 지금은 1입니다. |
| `seq` | int | 예 | 장치별 일련번호. 1부터 시작해 1씩 늘고 월 파일과 part를 넘어 이어집니다. |
| `ts` | int | 예 | 논리 시계(UTC 밀리초). 장치 안에서 엄격히 증가합니다. 아래 규칙입니다. |
| `k` | str | 예 | `rev`, `ovr`, `undo`, `cfg` 중 하나입니다. |

식별 규칙입니다.

- 이벤트 id는 `(장치 id, seq)`입니다. 문자열로는 `<장치 id>:<seq>`입니다.
- 장치 id와 학습자 id는 줄에 쓰지 않습니다. 파일 경로에서 얻습니다.
- 같은 키에 정규형이 같은 줄이 둘이면 중복입니다. 하나만 씁니다.
- 같은 키에 내용이 다른 줄이 둘이면 오류입니다. 조용히 버리지 않습니다(M7, X9, R4).
- Anki는 `INSERT OR IGNORE`와 테이블 전체 `max(id)+1`을 씁니다. 이 계약은 그 규칙을 따르지 않습니다(R4, X9).
- 전체 정렬 키는 `(ts, 장치 id, seq)`입니다. 장치 id는 ASCII 바이트 순으로 비교합니다. 키가 유일하므로 동률이 없습니다(H2, F3).

`ts` 쓰기 규칙입니다.

```text
ts = max(현재 시각 ms, 이 장치의 직전 ts + 1, 로컬 캐시의 모든 유효 이벤트 ts 최댓값 + 1)
```

1. 이 규칙은 hybrid logical clock과 같은 방식입니다. 다른 장치의 이벤트를 받은 뒤 쓴 줄은 반드시 더 큰 `ts`를 가집니다.
2. 시계가 느린 장치가 순차 사용에서 앞선 답변에 지는 문제를 이 규칙이 막습니다.
3. 시계가 과거로 돌아가도 `ts`는 줄지 않습니다(F4).
4. 서로 모르는 두 장치의 동시 이벤트는 벽시계 차이만큼 어긋납니다. 이 오차는 검출할 수 없습니다.
5. 추측입니다: 늦은 시계가 만드는 순서 오류는 드뭅니다. 영향은 한 카드의 스케줄에 그칩니다.
6. `ts`는 벽시계와 최대 10분(+) 어긋날 수 있습니다. 시각 지표는 `day`와 `off`를 씁니다.

검증기 규칙입니다.

| 규칙 | 값 | 코드 |
|---|---|---|
| 장치별 엄격 증가 | `ts[n+1] > ts[n]` | `E_TS` |
| 하한 | 1,700,000,000,000(2023-11) 이상 | `E_TS` |
| 상한 | 수신 시각 + `limits.ts_future_ms`(10분) 이하 | `E_TS` |

- 상한을 넘은 줄은 아직 전송 전입니다. 앱은 전송 전 줄의 `ts`만 순서를 지키며 다시 쓸 수 있습니다. 전송한 줄은 고치지 않습니다.
- 서버의 수신 시각은 서버가 요청을 받은 시각입니다. 로컬 verify는 수신 시각 자리에 실행 시점의 벽시계를 씁니다.
- 로컬 verify의 상한 `E_TS`는 전송 전에 고쳐야 한다는 뜻입니다. 고치기 전에는 보내지 않습니다.
- 시계가 뒤로 가지 않으면 서버를 통과한 줄은 나중의 로컬 verify도 통과합니다.
- 시험은 고정 시각을 인자로 넘깁니다. CLI는 실제 시계를 씁니다.
- 앱은 동기화 때 GitHub 응답의 `Date` 헤더와 장치 시계를 비교합니다. 5분 넘게 다르면 경고합니다. 이 방법은 미검증입니다.
- 근거 없는 값은 10분입니다. 추측입니다: 운영 중 조정합니다.

### 6.3 `rev` 이벤트 (복습 답변)

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `card` | str | 예 | card_key |
| `rating` | int | 예 | 1-4 (Again, Hard, Good, Easy) |
| `rk` | int | 예 | revlog kind. `rev`에서는 0-3입니다. 0 Learning, 1 Review, 2 Relearning, 3 Filtered(R12). |
| `fq` | str | 예(*) | 답변 직전 queue. `new`, `learn`, `day`, `review` 중 하나입니다. |
| `did` | str | 예(*) | 답변 시점의 deck_id |
| `odid` | str 또는 null | 아니오 | filtered deck이면 원래 deck_id |
| `ms` | int | 예 | 소요 시간. 0-3,600,000. 단조 시계로 잰 값입니다. |
| `ivl` | int | 예 | revlog의 새 interval. 0 이하는 초, 양수는 일입니다(L1). |
| `lastivl` | int | 예 | 직전 interval. 같은 부호 규칙 |
| `fac` | int | 예 | revlog factor. 0-10000 |
| `rr` | float 또는 null | 아니오 | 답변 직전 retrievability. 0-1 |
| `day` | str | 예(*) | 학습자 현지 날짜 `YYYY-MM-DD`. rollover를 반영합니다(M8). |
| `off` | int | 예(*) | UTC 오프셋(분). -840 이상 840 이하 |
| `sched` | str | 예 | `sm2`, `fsrs6`, `import` 중 하나입니다. |
| `cv` | str 또는 null | 예(*) | 덱 commit 앞 12자리 hex(H9, C3) |
| `bs` | list[str] | 아니오 | 이 답변이 그날 bury한 형제 카드의 접미사. 20개 이하 |
| `lk` | int | 아니오 | leech 부작용. 1이면 `leech` 태그, 2이면 태그와 suspend |
| `pe` | str 또는 null | 아니오 | 이 장치가 알던 이 카드의 마지막 유효 sched 쓰기 이벤트 id. 진단용입니다. |
| `after` | object 또는 null | 예(*) | 답변 후 스케줄 상태. 6.4절 |

(*) 표시 필드는 import 장치(`i-`)의 줄에서만 선택입니다. 이 장치에서는 null 또는 생략을 허용합니다.

null과 생략은 다른 바이트입니다.

- 읽는 쪽은 둘을 같은 값(없음)으로 접습니다.
- 중복 비교의 정규형은 둘을 구별합니다. 같은 id의 두 줄이 이 점만 달라도 오류입니다(6.2절).
- 일반 장치에서 null을 쓸 수 있는 키는 타입에 null이 있는 키뿐입니다. `bs`와 `lk`는 null을 거부합니다.
- 6.8절 예시의 `"pe":null`은 알던 sched 쓰기가 없다는 뜻입니다.
- 쓰는 쪽이 `pe`를 null로 쓸지 생략할지는 미검증입니다. writer 설계에서 정합니다.

(*) 필드의 읽기 규칙입니다.

1. 장치 id는 줄에 없습니다. 검증기는 파일 경로의 장치 id로 import 장치인지 정합니다.
2. 장치 id를 알 수 없으면 일반 장치로 읽습니다. (*) 필드를 모두 요구합니다.
3. 일반 장치(`d-`)에서는 (*) 키가 모두 있어야 합니다.
4. 일반 장치에서 `fq`, `did`, `day`, `off`는 null도 생략도 거부합니다.
5. 일반 장치에서 `cv`와 `after`는 null을 허용합니다. 키는 반드시 있어야 합니다.
6. import 장치에서 키의 생략과 null은 정규형이 다릅니다. 같은 키에 둘이 있으면 내용이 다른 오류입니다(6.2절).
7. 다시 직렬화할 때 생략은 생략으로, null은 null로 씁니다.
8. import 장치도 (*) 필드가 있으면 같은 타입과 범위 규칙을 따릅니다.
9. 필수 열이 `예`이고 (*)가 없는 필드는 모든 장치에서 필수입니다. 필수 열이 `아니오`인 필드는 모든 장치에서 선택입니다.
10. `after`가 있으면 그 안의 필수 필드도 같은 규칙으로 요구합니다.
11. 위반은 `E_SCHEMA`입니다.

규칙입니다.

- `fq`는 Anki의 답변 전 queue에서 옵니다. `learn`은 하루 안의 learning 단계입니다. `day`는 일 단위 learning입니다(gap 3).
- `(rk, fac)` 쌍으로 해석합니다. `rk=3`이고 `fac=0`이면 cram입니다. `fac`가 0이 아닌 `rk=3`은 정상 복습입니다(F5, R-prior-5).
- 지표는 cram을 뺍니다.
- `pe`는 접기에 영향을 주지 않습니다. 동시 답변의 빈도를 재는 데만 씁니다(7.6절).
- `lk`는 같은 줄 안의 부작용입니다. undo가 부작용까지 함께 되돌립니다(M1).
- Anki의 revlog는 정수 `id`를 씁니다. 이 계약은 `(장치 id, seq)`를 씁니다. 변환은 캐시의 몫입니다.

### 6.4 `after` 객체 (스케줄 상태, 전체 값)

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `ty` | int | 예 | 카드 type. 0 new, 1 learning, 2 review, 3 relearning |
| `qu` | int | 예 | 활성 queue. 0 new, 1 learning, 2 review, 3 day-learn. suspend와 bury는 여기 없습니다. |
| `due` | int, str, null | 예 | `qu`가 0이면 position(int). 1이면 epoch 초(int). 2나 3이면 현지 날짜 `YYYY-MM-DD`(str). Anki의 일 번호는 날짜로 바꿔 씁니다. |
| `ivl` | int | 예 | 일 단위 interval |
| `fac` | int | 예 | Anki card의 factor입니다. FSRS 여부와 무관합니다. |
| `left` | int | 예 | 남은 learning 단계 수입니다. 졸업하면 0입니다. |
| `s`, `d` | float 또는 null | 예 | FSRS stability, difficulty. SM-2이면 null |
| `dr`, `dec` | float 또는 null | 아니오 | desired retention, decay(H16) |
| `lrt` | int 또는 null | 아니오 | 마지막 복습 시각(epoch 초) |
| `pos` | int 또는 null | 아니오 | 원래 새 카드 position |
| `odue` | int 또는 null | 아니오 | filtered deck 중의 원래 due. 이름만 예약합니다. |

규칙입니다.

1. `after`에 `reps`와 `lapses`가 없습니다. 이벤트에서 세어 얻습니다(7.3절).
2. 일 번호를 쓰지 않습니다. 날짜 문자열을 씁니다. 캐시가 자기 epoch로 일 번호를 계산합니다(V1:189).
3. `fac`는 FSRS를 켜도 0이 아닙니다. 졸업한 카드(`ty` 2, 3)는 SM-2 규칙으로 갱신합니다. 시작은 2500이고 Again은 -200(하한 1300), Hard는 -150, Easy는 +150, Good은 유지입니다. 재학습 카드는 lapse 때의 값을 유지합니다. 한 번도 졸업하지 않은 카드(`ty` 0, 1)와 forget 직후에는 0입니다. 이 규칙은 oracle(anki 26.11)에서 확인했습니다(O03, 2026-12-17).
   - 3a. `left`는 남은 단계 수만 담습니다. 옛 Anki의 `단계 + 오늘 남은 단계*1000` 인코딩을 쓰지 않습니다. 읽는 쪽은 1000 이상의 값도 받지만 바꾸지 않고 그대로 접습니다. 그래서 1001과 1은 다른 상태입니다. 쓰는 쪽은 1000 미만 값만 냅니다.
   - 3b. FSRS의 `rev.fac`(6.3)는 `after.fac`와 다릅니다. 난이도 `d`에서 `round(((d-1)/9+0.1)*1000)`으로 옵니다. 범위는 100 안팎에서 1100입니다. cram(`rk=3`)은 FSRS 여부와 무관하게 0입니다.
   - 3c. `after.odue`는 filtered deck을 벗어난 답변 뒤에 항상 0입니다.
   - 3d. `left`, `fac` 같은 숫자의 의미는 위 규칙이 정하고 oracle에서 확인했습니다. 값의 범위는 6.4.1절이 고정합니다.
4. 신규 카드의 초기 상태는 type 0, queue 0, `due`는 노트의 `pos`입니다. 교사가 `pos`를 바꾸면 이벤트가 없는 카드의 순서가 바뀝니다(V1 규칙 17).

### 6.4.1 값 범위 (6.3, 6.4, 6.5 공통)

표가 말하지 않은 범위는 아래 표와 규칙이 고정합니다. 위반은 모두 `E_SCHEMA`입니다. `ts`의 하한과 상한만 `E_TS`입니다.

1. 정수는 JSON 정수입니다. `1.0`과 `true`는 정수가 아닙니다.
2. 정수의 범위는 -(2^53-1) 이상 2^53-1 이하입니다. JSON 구현 사이의 호환을 위해서입니다.
3. 부동소수 필드는 JSON 정수 표기(`2`)도 받습니다. 정규형은 `2.0`입니다.
4. 부동소수는 유한해야 합니다. 절댓값이 1e9 이하여야 하고, 이 검사는 반올림 전에 합니다.
5. 6.1절의 반올림 뒤에 아래 표의 하한과 상한을 검사합니다. `dr`이 1.0000004이면 1.0으로 반올림되어 통과합니다.

| 필드 | 범위 |
|---|---|
| `rev.ivl`, `rev.lastivl` | 정수 한계 안의 모든 값. 0 이하는 초, 양수는 일입니다. |
| `after.ivl` | 0 이상 |
| `after.left` | 0 이상. 1000 이상의 옛 packed 값도 받지만 변환하지 않습니다(규칙 3a). |
| `after.fac` | 0 이상 10000 이하. `rev.fac`와 같은 범위입니다. 의미는 규칙 3이 정합니다. |
| `after.dr` | 0 이상 1 이하 |
| `after.dec`, `after.s`, `after.d` | 유한한 수. 이 계약은 더 좁히지 않습니다(O09). |
| `after.lrt`, `after.pos`, `after.odue` | 0 이상 |
| `ovr extend`의 `new`, `rev` | 0 이상. 상한은 정수 한계뿐입니다. |

범위를 넓히는 변경은 14.2절의 선택 필드 규칙처럼 검증기를 먼저 배포합니다. 좁히는 변경은 호환이 깨집니다.

`ts`의 검사는 두 층입니다.

1. 줄을 읽을 때는 1 이상인지만 봅니다. 위반은 `E_SCHEMA`(V05)입니다.
2. 하한 1,700,000,000,000과 상한은 장치 줄 묶음을 검사하는 쪽이 봅니다. 위반은 `E_TS`입니다(6.2절, V08).
3. 상한은 수신 시각을 아는 검사에서만 봅니다.
4. 접기와 캐시 재구축은 하한과 상한을 다시 검사하지 않습니다.

`after.due`의 규칙입니다.

1. `due`는 null이거나 `qu`에 맞아야 합니다. null은 모든 `qu`에서 허용합니다.
2. `qu`가 0이면 0 이상의 정수 position입니다.
3. `qu`가 1이면 0 이상의 정수 epoch 초입니다.
4. `qu`가 2나 3이면 실제로 있는 달력 날짜 `YYYY-MM-DD`입니다. 2026-02-30은 거부합니다.
5. 이 계약은 `ty`와 `qu`의 조합을 검사하지 않습니다.

`undo`의 `tgt`와 `seq`의 범위(1 이상)는 6.6절이 정합니다.

### 6.5 `ovr` 이벤트 (학습자의 개입)

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `op` | str | 예 | 아래 표의 op |
| `tgt` | str | 예 | card_key, note_id, deck_id 중 op가 정합니다. |
| `val` | op별 | 예 | 아래 표 |
| `pe` | str 또는 null | 아니오 | `rev.pe`와 같습니다. `sched`일 때만 씁니다. |
| `after` | object | `sched`일 때 예 | 6.4절의 전체 상태 |
| `day`, `off` | str, int | `bury`, `extend`일 때 예 | 6.3절과 같음 |

| op | 대상 | `val` | 쓰는 레지스터 | 비고 |
|---|---|---|---|---|
| `susp` | card_key | bool | `susp[card]` | suspend 여부 |
| `bury` | card_key | bool | `bury[card]` | true이면 이벤트의 `day`까지 bury합니다. false이면 해제합니다. 형제 bury도 지웁니다. |
| `flag` | card_key | int 0-7 | `flag[card]` | |
| `tag` | note_id | `{"n": 태그, "on": bool}` | `tag[note, n]` | `n`은 `marked` 또는 `leech`만 허용합니다. 자유 입력 텍스트를 수집하지 않기 위해서입니다. |
| `sched` | card_key | `{"why": 이유, "rc": bool}` | `sched[card]` | `why`는 `forget`, `setdue`, `repos`, `resched`, `import` 중 하나입니다. `rc`가 true이면 reps와 lapses 세기를 0으로 되돌립니다. |
| `extend` | deck_id | `{"new": int, "rev": int}` | `ext[deck, day]` | 그날의 한도 증가 누적 총량입니다. 더하기가 아닙니다. |

`ovr`의 키는 op마다 정해져 있습니다. 아래 표에 없는 키는 거부합니다(`E_SCHEMA`).

| op | 필수 키 | 허용하는 선택 키 |
|---|---|---|
| `susp`, `flag`, `tag` | `v`, `seq`, `ts`, `k`, `op`, `tgt`, `val` | 없음 |
| `bury` | 위와 같고 `day`, `off` | 없음 |
| `sched` | 위와 같고 `after` | `pe` |
| `extend` | 위와 같고 `day`, `off` | 없음 |

1. `bury`는 `val`이 true여도 false여도 `day`와 `off`가 필수입니다. 해제 줄도 같은 형식입니다.
2. 해제 줄의 `day`는 접기에 쓰이지 않습니다. 값은 6.3절의 규칙을 따릅니다.
3. `susp`, `flag`, `tag`에는 `after`, `pe`, `day`, `off`를 쓰지 않습니다.
4. `sched`에는 `day`와 `off`를 쓰지 않습니다.
5. `extend`에는 `after`와 `pe`를 쓰지 않습니다.
6. `pe`는 값이 null이어도 `sched`가 아니면 거부합니다.
7. `val`이 객체이면 위 op 표의 `val` 열에 적은 키만 정확히 가져야 합니다. 빠지거나 남는 키는 거부합니다.
8. 새 버전을 읽는 쪽(14.2절)은 위 표에 없는 키를 버립니다. 필수 키는 그때도 요구합니다.

- `extend`는 누적 총량이라 last-writer로 병합됩니다. 더하기는 두 장치에서 한쪽을 잃습니다(X4).
- 두 장치가 같은 날 동시에 `extend`하면 한쪽이 집니다. 수용합니다.
- `why`를 revlog kind로 옮기는 규칙입니다. 추측입니다: `forget`과 `setdue`는 4(Manual), `resched`는 5(Rescheduled)입니다. oracle과 Anki 소스로 확인합니다. 미검증입니다(13절의 O07).
- 일괄 작업은 여러 줄을 씁니다. 묶음 undo는 연속된 `undo` 줄입니다.
- 이 계약은 reposition의 "다른 카드 밀기(shift)"를 지원하지 않습니다. `repos`는 카드별 `after`입니다.

### 6.6 `undo` 이벤트와 보상 이벤트

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `tgt` | int | 예 | 취소할 줄의 `seq` |
| `td` | str | 아니오 | 대상 장치 id입니다. import 장치(`i-`)나 같은 학습자의 일반 장치(`d-`)입니다. 생략하면 이 장치입니다. |
| `to` | int | 아니오 | 범위의 끝 `seq`(포함). `td`가 있을 때만 허용합니다. |

규칙입니다.

1. `undo`는 보상 이벤트입니다. 이미 쓴 줄은 지우지 않습니다(V1 규칙 7, M1).
2. 대상은 `rev` 또는 `ovr`입니다. `undo`와 `cfg`는 취소할 수 없습니다.
3. `td`가 없으면 대상은 같은 장치의 `seq`가 더 작은 줄입니다. `td`가 있으면 대상은 그 장치의 줄이고 범위로 되돌릴 수 있습니다.
   - `td`는 대상 장치를 가리키며 쓰는 장치를 가리키지 않습니다.
   - 같은 학습자의 어느 장치든 `td`로 그 학습자의 어느 장치의 줄이든 되돌릴 수 있습니다.
   - 일반 장치를 가리키는 `td`는 갈림 처리(9.6절)가 옮긴 undo를 위한 것입니다.
   - `td`가 장치 id 형식이 아니면 서버는 `E_SCHEMA`로 거부합니다.
4. 대상 하나에 undo는 하나입니다. 서버(V09)는 한 장치의 줄 흐름 안에서 같은 대상의 두 번째 undo를 거부합니다.
   - 줄 흐름은 part 파일을 이은 것입니다.
   - 다른 장치가 쓴 겹치는 undo는 거부하지 않습니다. 도착 순서가 결과를 바꾸면 안 되기 때문입니다.
   - 읽는 쪽은 `double_undo` 경고만 남깁니다. 정렬 키가 나중인 undo가 두 번째입니다.
   - 취소 집합은 합집합이라 도착 순서와 무관하게 같습니다.
5. undo의 undo(redo)는 없습니다. 다시 하려면 새 `rev` 또는 `ovr`를 씁니다.
6. 취소는 집합 연산입니다. 줄의 도착 순서와 무관합니다.
7. 대상이 로그에 없으면 읽는 쪽이 무시하고 `dangling_undo`를 표시합니다. 단일 undo는 길이 1인 범위로 봅니다. 범위 안에 `rev`나 `ovr` 줄이 하나도 없을 때만 대상이 없는 것입니다. 일부만 비어 있으면 있는 줄만 취소합니다. 규칙 2, 3, 5, 8을 어기거나 `to`가 `tgt`보다 작은 undo는 취소하지 않고 `invalid_undo`로 표시합니다. 이 경우는 `dangling_undo`가 아닙니다. 검증기는 다르게 다룹니다.
   - `td`가 없는 undo는 같은 장치에 `seq`가 더 작은 `rev`나 `ovr` 줄이 있어야 합니다.
   - `td`가 있는 undo는 범위(`tgt`부터 `to`까지)에 그 장치의 `rev`나 `ovr` 줄이 하나라도 있어야 합니다.
   - 어긴 줄은 `E_SCHEMA`로 거부합니다. 로컬 L1도 같습니다.
   - 추정입니다: 서버 V09도 같은 규칙입니다. 서버 검증기 구현이 아직 없어 확인하지 못했습니다.
   - 대상 장치 파일이 아직 없는 폴더에서는 거짓 오류가 날 수 있습니다. 그래서 L1은 동기화(9.4절)를 마친 폴더에서 실행합니다.
8. `cfg`는 취소하지 않습니다. 새 `cfg`로 덮어씁니다.

### 6.7 `cfg` 이벤트 (학습자 설정)

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `key` | str | 예 | 아래 표의 키 |
| `scope` | str | 예 | `all`, `d:<deck_id>`, `p:<preset_id>` 중 하나입니다. |
| `val` | 값 | 예 | 아래 표의 타입 또는 null입니다. null은 모든 키에서 허용하며 키를 지웁니다. `scope` 규칙은 null에도 적용합니다. `app`의 null은 쓴 장치의 항목만 지웁니다. |

| key | 허용 scope | val 타입 |
|---|---|---|
| `rollover` | `all` | int 0-23 |
| `fsrs` | `all` | bool. Anki는 FSRS를 collection 전역 스위치로 둡니다(R13). |
| `new_limit`, `review_limit` | `d:`, `p:` | int 0-9999 |
| `dr` | `all`, `d:`, `p:` | float 0.70-0.99 |
| `fsrs_params` | `all`, `p:` | float 배열. 길이 17, 19, 21 중 하나(H16) |
| `app` | `all` | 문자열. `^[0-9]+\.[0-9]+\.[0-9]+([-+][0-9A-Za-z.-]{1,20})?$` |

- 이 표 밖의 키와 타입은 거부합니다. `cfg`가 자유 텍스트 통로가 되지 않게 하기 위해서입니다.
- IANA 시간대 이름은 보내지 않습니다. "오늘"은 읽는 장치가 자기 OS 시간대와 `rollover`로 계산합니다.
- `app`은 쓴 장치별로 따로 보관합니다. 마지막 쓰기 규칙은 장치 안에서만 적용됩니다.
- 유효 설정은 아래 순서로 덮어씁니다. 교사 preset, `cfg all`, `cfg p:<preset>`, `cfg d:<deck>`입니다.

### 6.8 예시 JSONL

장치 `d-k3q7x2m6a4tb`의 `learners/1234567/events/d-k3q7x2m6a4tb/2026-12.jsonl` 예시입니다. 한 줄이 한 이벤트입니다.
FSRS 수치(`s`, `d`)는 설명용이고 미검증입니다. `fac`와 `left`는 6.4절 규칙을 따릅니다.

```jsonl
{"v":1,"seq":1,"ts":1797471000000,"k":"cfg","key":"rollover","scope":"all","val":4}
{"v":1,"seq":2,"ts":1797471000001,"k":"cfg","key":"app","scope":"all","val":"0.1.0"}
{"v":1,"seq":3,"ts":1797471123456,"k":"rev","card":"e4ajq7ngxz5k2mrw-t9f3a1c07","rating":3,"rk":0,"fq":"new","did":"m5xk2r7tq3ab","ms":8421,"ivl":-600,"lastivl":0,"fac":224,"day":"2026-12-17","off":540,"sched":"fsrs6","cv":"a1b2c3d4e5f6","bs":["t5d0e77b2"],"pe":null,"after":{"ty":1,"qu":1,"due":1797471723,"ivl":0,"fac":0,"left":1,"s":2.3065,"d":2.1175,"lrt":1797471123}}
{"v":1,"seq":4,"ts":1797471730000,"k":"rev","card":"e4ajq7ngxz5k2mrw-t9f3a1c07","rating":3,"rk":0,"fq":"learn","did":"m5xk2r7tq3ab","ms":5100,"ivl":1,"lastivl":-600,"fac":224,"day":"2026-12-17","off":540,"sched":"fsrs6","cv":"a1b2c3d4e5f6","pe":"d-k3q7x2m6a4tb:3","after":{"ty":2,"qu":2,"due":"2026-12-18","ivl":1,"fac":2500,"left":0,"s":2.3065,"d":2.1175,"lrt":1797471730}}
{"v":1,"seq":5,"ts":1797471800000,"k":"ovr","op":"tag","tgt":"e4ajq7ngxz5k2mrw","val":{"n":"marked","on":true}}
{"v":1,"seq":6,"ts":1797471860000,"k":"undo","tgt":5}
{"v":1,"seq":7,"ts":1797471900000,"k":"ovr","op":"bury","tgt":"e4ajq7ngxz5k2mrw-t5d0e77b2","val":true,"day":"2026-12-17","off":540}
{"v":1,"seq":8,"ts":1797472000000,"k":"ovr","op":"extend","tgt":"m5xk2r7tq3ab","val":{"new":5,"rev":0},"day":"2026-12-17","off":540}
{"v":1,"seq":9,"ts":1797558000000,"k":"rev","card":"e4ajq7ngxz5k2mrw-t9f3a1c07","rating":1,"rk":1,"fq":"review","did":"m5xk2r7tq3ab","ms":12090,"ivl":-600,"lastivl":1,"fac":444,"rr":0.84,"day":"2026-12-18","off":540,"sched":"fsrs6","cv":"a1b2c3d4e5f6","lk":1,"pe":"d-k3q7x2m6a4tb:4","after":{"ty":3,"qu":1,"due":1797558600,"ivl":1,"fac":2300,"left":1,"s":0.9,"d":4.1,"lrt":1797558000}}
{"v":1,"seq":10,"ts":1797558100000,"k":"ovr","op":"sched","tgt":"e4ajq7ngxz5k2mrw-t9f3a1c07","val":{"why":"forget","rc":true},"pe":"d-k3q7x2m6a4tb:9","after":{"ty":0,"qu":0,"due":1024,"ivl":0,"fac":0,"left":0,"s":null,"d":null}}
{"v":1,"seq":11,"ts":1797558200000,"k":"ovr","op":"susp","tgt":"e4ajq7ngxz5k2mrw-t5d0e77b2","val":true}
```

예시 설명입니다.

- `seq` 3은 새 카드의 첫 답변입니다. 형제 카드 `t5d0e77b2`를 그날 bury합니다(`bs`).
- `seq` 5는 태그를 켭니다. `seq` 6이 이를 취소합니다. 접으면 `marked`는 꺼진 상태입니다.
- `seq` 7은 형제 카드를 사용자가 bury합니다. `bury` 레지스터에 `{day: 2026-12-17, src: user}`가 들어갑니다.
- `seq` 9는 review 카드를 Again으로 답해 lapse가 됩니다. `lk:1`은 leech 태그 표시를 설명하기 위한 값입니다. 실제 leech는 임계값에 도달할 때입니다.
- `seq` 4는 졸업한 카드의 `after.fac` 2500을 보입니다. `seq` 9는 Again으로 2300이 됩니다. `left`는 남은 단계 수입니다.
- 세 `rev` 줄의 `fac`는 FSRS의 revlog factor입니다. 난이도 `d`에서 옵니다(6.4절 규칙 3b).
- `seq` 10은 forget입니다. `after`에 전체 새 카드 상태가 있고 `rc`가 true라서 세기를 0으로 되돌립니다.
- `seq` 4의 `pe`는 `seq` 3을 가리킵니다. 같은 장치의 직전 sched 쓰기입니다.

### 6.9 파일 롤오버와 크기

| 항목 | 계약 값 | 근거 |
|---|---|---|
| 파일 이름 | `<YYYY-MM>.jsonl`, 이어서 `<YYYY-MM>.p2.jsonl`, `.p3.jsonl` | R-git-11 |
| 월 기준 | 이벤트 `ts`의 UTC 월 | 결정 |
| 롤오버 | 다음 줄을 더하면 크기가 `limits.part_bytes`(기본 524,288 byte, 512 KiB) 이상이 될 때 다음 part를 엽니다. 그래서 writer가 쓴 part는 기본값에서 524,288 byte 미만입니다. 빈 part에는 항상 씁니다. | R-git-11 (약 512 KB shard 권고) |
| part 번호 | 첫 파일은 번호가 없고 이어서 2-99입니다. 한 달 최대 99개입니다. 번호가 빠지면 `E_PATH`입니다. 99번이 찼으면 writer는 `E_SIZE`를 내고 아무것도 쓰지 않습니다. `ts`가 다음 달로 넘어가면 다시 씁니다. | 결정 |
| seq 연속 | part 경계를 넘어 `seq`가 1씩 늘어야 합니다. | M7 |
| 한 줄 최대 | 4,096 byte(LF 포함) | 결정 |

- GA-f25의 시뮬레이션은 하루 300회, 이벤트당 약 156 byte를 가정했습니다. 월 파일이 1.4 MB가 되어 object 1 MB 권고를 넘었습니다.
- 이 계약의 줄은 더 큽니다. 크기 모델은 11.7절에 있습니다.
- 예: part가 523,000 byte이고 다음 줄이 1,288 byte이면 합이 524,288 byte입니다. 그래서 다음 part를 엽니다.
- 한 달의 `ts`가 월 경계를 넘나드는 파일은 거부하지 않습니다. 시계 변경 때문입니다.
- 위 '월 기준'에는 예외가 하나 있습니다. writer는 가장 새 파일의 월보다 이른 월의 파일에 쓰지 않습니다. 그런 `ts`는 가장 새 파일에 붙입니다. 6.2절의 `ts` 규칙으로는 이 writer에서 생기지 않는 경우입니다.

### 6.10 쓰기 규칙 (writer)

1. 앱 프로세스 하나만 이벤트 파일에 씁니다. 파일 잠금(`flock` 또는 Windows 대응)을 쥡니다(M3).
2. append 전에 파일이 LF로 끝나는지 봅니다. 아니면 마지막 LF 뒤를 잘라냅니다. 동기화는 완전한 줄만 보내야 하고(V04, V06), 그러면 이 일이 전송한 바이트를 건드리지 않습니다. writer는 `sync-state.json`을 읽지 않습니다.
3. 줄을 쓰고 `fsync`합니다. macOS에서는 `F_FULLFSYNC`를 씁니다. 새 파일이면 디렉터리도 `fsync`합니다(U5, M3).
4. 앱 시작 때 비어 있지 않은 가장 새 part 둘을 읽어 마지막 `seq`와 `ts`를 복구합니다. 두 part는 `seq`와 `ts`가 이어져야 합니다. 더 오래된 part의 구멍은 전체 읽기와 verify가 찾습니다. 어느 달이든 part 번호가 빠지면 `E_PATH`로 시작을 거부합니다.
5. 줄을 파일에 쓰고 `fsync`한 뒤, 같은 프로세스에서 SQLite 트랜잭션으로 캐시를 갱신합니다. 파일과 SQLite를 한 트랜잭션으로 묶을 수 없습니다. 둘 사이에서 죽거나 갱신이 실패해도 다음 증분 갱신이 새 줄을 읽어 따라잡습니다(8.3절 규칙 4). 쓴 줄은 지우지 않습니다. 파일이 원천입니다. 캐시가 틀리면 재구축으로 고칩니다(결정 4).
6. Windows를 지원합니다(2026-12-17 결정, K10). 잠금은 표준 라이브러리 `msvcrt`를 씁니다. `msvcrt.locking`의 `LK_NBLCK`으로 `lock` 파일 첫 1바이트를 잠급니다. POSIX의 `flock`과 같게 즉시 거부하고, 프로세스가 죽으면 OS가 풉니다. 잠금 없이 쓰지 않습니다. 이벤트 파일은 바이너리로 열어 LF만 씁니다. 텍스트 모드는 LF를 CR LF로 바꾸기 때문입니다. Windows에는 디렉터리 `fsync`가 없어 3번의 디렉터리 `fsync`를 건너뜁니다. 파일 `fsync`는 유지합니다. 열린 파일 위의 교체(`os.replace`)가 `PermissionError`를 내면 짧게 다시 시도합니다. 권한 비트 `0700`과 `0600`은 POSIX에서만 보안 수단입니다. 실기 시험은 GitHub Actions의 Windows 실행입니다.

---

## 7. 상태 모델

### 7.1 원칙

1. 상태는 이벤트의 순수 함수입니다. 입력은 유효 이벤트 집합, 덱 체크아웃, "오늘" 날짜뿐입니다.
2. 접기(fold)에서 스케줄러를 다시 돌리지 않습니다. 스케줄을 바꾸는 이벤트가 전체 `after`를 담습니다.
3. 상태는 레지스터의 모음입니다. 레지스터마다 정렬상 마지막 쓰기(last-writer)가 이깁니다.
4. 합산 값(`reps`, `lapses`, 일일 counter)은 레지스터가 아닙니다. 유효 이벤트를 세어 얻습니다.
5. 정렬 키는 `(ts, 장치 id, seq)`입니다. 동률이 없는 전순서입니다.

이 원칙이 Critique의 모순을 닫습니다. v1의 "상태 = 카드별 최신 `after`"는 두 가지가 틀렸습니다.

- overlay 이벤트는 `after`가 없습니다. 최신 이벤트가 overlay이면 상태가 비었습니다(X5).
- 두 장치가 같은 카드를 답하면 늦은 `after`가 다른 장치의 `reps`와 `lapses`를 잃습니다(CGM-g6).

이제 스케줄을 바꾸는 `ovr sched`도 `after`를 담습니다. 스케줄을 바꾸지 않는 op는 별도 레지스터에 씁니다. 합산 값은 세어서 얻습니다.

기각한 대안은 두 가지입니다.

- 스케줄러 replay 접기(초안 B). 늦은 답변을 이른 답변의 결과 위에서 다시 계산합니다. 정확하지만 FSRS parity와 f32/f64 차이에 의존합니다(V1:1035, OW). 10만 이벤트 replay 성능은 측정하지 않았습니다. 미검증입니다(K9).
- `after`에 `reps`를 저장하는 델타 합치기(초안 C). 규칙이 늘고 undo와 얽힙니다.

### 7.2 레지스터

| 레지스터 | 키 | 쓰는 이벤트 | 값 |
|---|---|---|---|
| `sched` | card | `rev`(after), `ovr sched`(after) | after 객체 |
| `susp` | card | `ovr susp`, `rev.lk=2` | bool |
| `bury` | card | `ovr bury`, `rev.bs` | `{day, src}` 또는 없음. `src`는 `user` 또는 `sched` |
| `flag` | card | `ovr flag` | int |
| `tag` | (해석한 note_id, 태그 이름) | `ovr tag`, `rev.lk` | bool |
| `ext` | (deck, 날짜) | `ovr extend` | `{new, rev}` 누적 총량 |
| `cfg` | (key, scope) | `cfg` | JSON 값. null이면 삭제 |
| `app` | 장치 id | `cfg app` | 문자열. null이면 그 장치 항목을 지웁니다. |

- 접기 함수는 덱을 모릅니다. 접기 결과에 `sched`가 없는 카드의 초기값은 type 0, queue 0입니다. `due`는 노트의 `pos`이고 읽는 쪽이 덱 저장소에서 채웁니다. `initial_state(card, pos=None)`은 `pos`가 없으면 `due`를 `None`으로 둡니다. 초기값은 레지스터에 쓰지 않으므로 digest에 들어가지 않습니다.
- `bury`는 사용자 bury와 형제 bury를 한 레지스터에 둡니다. 마지막 쓰기가 이깁니다. `ovr bury false`가 둘 다 지웁니다.
- 둘 다 "그날 끝까지"라는 같은 뜻이라 합치는 데 손실이 없습니다. 추측입니다: Anki의 queue -2와 -3이 같은 날 끝에 풀린다는 가정입니다. 미검증입니다(O05).

### 7.3 접기 알고리즘 (의사코드)

```python
INITIAL = {"ty": 0, "qu": 0, "due": None, "ivl": 0, "fac": 0, "left": 0, "s": None, "d": None}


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
        key = (dev, e.seq)
        if key in poisoned:
            continue
        if key in E:
            if canon(E[key]) != canon(e):  # 같은 키, 다른 내용
                poisoned.add(key)
                del E[key]
                integrity_error(key)  # 두 줄을 모두 제외하고 알립니다
            continue
        E[key] = e

    # 2단계. 취소 집합. 도착 순서와 무관한 집합 연산입니다.
    ranges, invalid, dangling = [], [], []
    for (dev, seq), e in E.items():
        if e.k != "undo":
            continue
        tdev, lo, hi = e.td or dev, e.tgt, e.to or e.tgt
        if e.td is None and (e.tgt >= seq or e.to is not None):
            invalid.append((dev, seq))  # 6.6 규칙 3
        elif e.td is not None and not is_device_id(e.td):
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

    def cancelled(dev, seq):
        return any(d == dev and lo <= seq <= hi for d, lo, hi in ranges)

    # 3단계. 유효 이벤트. undo 줄은 접기에 들어가지 않습니다. cfg는 취소할 수 없습니다.
    eff = [
        e
        for (dev, seq), e in E.items()
        if e.k == "cfg" or (e.k in ("rev", "ovr") and not cancelled(dev, seq))
    ]
    eff.sort(key=sort_key)

    # 4단계. 순서대로 적용
    S = State()  # 레지스터와 보조 합계
    for e in eff:
        if e.k == "rev":
            c = resolve(e.card, aliases)
            n = c.split("-", 1)[0]  # note_id
            if e.after is not None:
                note_sched_writer(S, c, e, cancelled)
                S.sched[c] = e.after
            S.hist.setdefault(c, []).append(e)  # reps와 lapses의 원천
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
        elif e.k == "ovr":
            apply_ovr(S, e, aliases, cancelled)
        else:  # cfg
            if e.key == "app":
                if e.val is None:
                    S.app.pop(e.dev, None)  # 쓴 장치의 항목만 지웁니다
                else:
                    S.app[e.dev] = e.val
            elif e.val is None:
                S.cfg.pop((e.key, e.scope), None)
            else:
                S.cfg[(e.key, e.scope)] = e.val
    return S


def apply_ovr(S, e, aliases, cancelled):
    if e.op == "tag":
        # aliases의 notes 항목만 따릅니다(4.4절). rev의 leech 태그와 같은 note_id입니다.
        n = resolve_note(e.tgt, aliases)
        S.tag[(n, e.val["n"])] = e.val["on"]
        return
    if e.op == "extend":
        S.ext[(e.tgt, e.day)] = e.val  # 누적 총량. 덮어씁니다
        return
    c = resolve(e.tgt, aliases)
    if e.op == "susp":
        S.susp[c] = e.val
    elif e.op == "bury":
        if e.val:
            S.bury[c] = Bury(day=e.day, src="user")
        else:
            S.bury.pop(c, None)
    elif e.op == "flag":
        S.flag[c] = e.val
    elif e.op == "sched":
        note_sched_writer(S, c, e, cancelled)
        S.sched[c] = e.after
        if e.val["rc"]:
            S.hist[c] = []  # 여기서부터 다시 셉니다


def note_sched_writer(S, c, e, cancelled):
    prev = S.last_writer.get(c)  # 접기 순서상 직전 sched 쓰기
    pe_ok = (e.pe == prev) or (e.pe is not None and cancelled(*split_id(e.pe)))
    if prev is not None and not pe_ok:
        S.forks.append((c, event_id(e), prev))  # 동시 답변의 흔적. 상태는 바꾸지 않습니다
    S.last_writer[c] = event_id(e)
```

파생 값입니다. 모두 접은 결과에서 계산합니다.

```python
def is_cram(h):
    return h.rk == 3 and h.fac == 0


def reps(S, c):
    return sum(1 for h in S.hist.get(c, []) if not is_cram(h))


def lapses(S, c):
    return sum(
        1 for h in S.hist.get(c, []) if not is_cram(h) and h.fq == "review" and h.rating == 1
    )


def effective_queue(S, c, today):  # today는 읽는 장치가 정합니다
    if S.susp.get(c):
        return "suspended"
    b = S.bury.get(c)
    if b is not None and b.day == today:
        return "buried-" + b.src
    return (S.sched.get(c) or initial_state(c))["qu"]


def new_studied(S, deck, day):  # 부모 전파는 덱 트리로 계산합니다
    return sum(S.cnt[(d, day, "new")] for d in subtree(deck))


def review_studied(S, deck, day):
    return sum(S.cnt[(d, day, "review")] for d in subtree(deck))


def limit_extension(S, deck, day):
    return S.ext.get((deck, day), {"new": 0, "rev": 0})
```

- `learn` 줄도 `cnt`에 `learn` 버킷으로 세지만 한도에는 들어가지 않습니다. `bucket(fq)`는 `new`는 `new`, `day`와 `review`는 `review`, `learn`은 `learn`입니다. `new_studied`와 `review_studied`는 `learn` 버킷을 읽지 않습니다. Anki가 intraday learning을 한도에 세지 않기 때문입니다(gap 3). `ms`는 `fq`, `did`, `day`가 있는 모든 줄이 더합니다. `deck_day`의 digest에는 `learn` 행이 들어갑니다.
- `lapses`의 규칙은 추측입니다: Anki의 lapse 규칙을 이벤트 필드로 옮긴 것입니다. 미검증입니다(O04).
- filtered deck의 집계는 S02의 `update_deck_stats` 이식이 정합니다. 이벤트에 `did`와 `odid`가 모두 있습니다(H3).
- 취소된 `rev`는 `sched`, `reps`, counter, `bs`, `lk`에서 모두 빠집니다. 별도 복원 코드가 없습니다(M1).
- 장치별 직전 `after`를 복원하는 chain walk는 필요 없습니다. 남은 이벤트를 다시 접으면 같은 결과가 나옵니다.
- 모든 지표는 유효 이벤트만 씁니다. 취소된 줄은 감사용으로만 남습니다.
- 알 수 없는 `ovr` op와 `cfg` 키의 줄은 접기에서 건너뜁니다. 구현은 그 수를 `unknown_skipped`에 셉니다. 중복 제거 뒤의 줄 수입니다.
- 알 수 없는 줄도 로그에 있는 줄입니다. 알 수 없는 `ovr` 줄 하나를 가리키는 `undo`는 `dangling_undo`가 아닙니다.
- 알 수 없는 `cfg`나 알 수 없는 `k`의 줄 하나를 가리키는 `undo`는 무효입니다(6.6절 규칙 2). 구현은 `invalid_undos`에 모읍니다.
- 알 수 없는 줄도 같은 키에 내용이 다른 줄이 둘이면 두 줄 모두 접기에서 뺍니다. 비교는 줄 전체의 정규형으로 합니다(6.1절 규칙 4). 구현은 줄 전체의 정규형 바이트로 비교합니다.

### 7.4 순서와 undo 예시

두 장치가 같은 카드를 답한 경우입니다.

| 이벤트 | 장치 | seq | ts | 내용 |
|---|---|---|---|---|
| A8 | `d-aaaaaaaaaaaa` | 8 | 1000 | `rev` Good, `after`=SA |
| B3 | `d-bbbbbbbbbbbb` | 3 | 1000 | `rev` Again, `after`=SB |
| B4 | `d-bbbbbbbbbbbb` | 4 | 1400 | `undo` tgt 3 |

| 경우 | 접는 순서 | 결과 |
|---|---|---|
| B4가 아직 도착하지 않음 | A8, B3 (ts 동률이라 장치 id 순) | `sched`=SB. `reps`=2. SA는 스케줄에 반영되지 않습니다. |
| B4가 도착함 | A8 (B3은 취소됨) | `sched`=SA. `reps`=1. |

모든 장치가 같은 접기 결과를 얻습니다. 도착 순서와 무관합니다. 이 성질이 "다중 장치 verify" 테스트의 기준입니다(H2).

시계가 느린 장치의 순차 사용입니다.

| 단계 | 장치 | 벽시계 ts | 쓰는 ts | 이유 |
|---|---|---|---|---|
| 1 | A | 10:00:00 | 10:00:00.000 | 정상 시계 |
| 2 | B (1시간 느림, A의 줄을 받음) | 09:05:00 | 10:00:00.001 | `max(현재, 직전+1, 본 최댓값+1)` |
| 결과 | | | B의 답변이 A의 답변 뒤에 정렬됨 | 순차 사용의 최신 상태가 이깁니다. |

### 7.5 일일 counter와 bury

일일 counter입니다.

- `new_studied(D, X)`는 `day=X`, `fq=new`, `did`가 D 또는 D의 자손인 유효 `rev`의 수입니다.
- `review_studied(D, X)`는 `fq`가 `day` 또는 `review`인 유효 `rev`의 수입니다.
- `fq=learn` 줄은 `learn` 버킷에 세지만 한도에는 들어가지 않습니다. 그 카드의 첫 답변이 이미 `new`로 세어졌습니다(V1:1421의 설명).
- 부모 덱 전파는 덱 트리에서 계산합니다. 이벤트는 `did`만 담습니다(H3).
- 한도 증가는 `ext[D, X]`의 `new`와 `rev`를 더합니다.
- 오프라인 장치는 다른 장치의 오늘 복습 수를 모릅니다. 한도를 넘을 수 있습니다. 영향 크기는 미검증입니다.

bury입니다.

- bury는 `bury[card].day`가 오늘이면 유효합니다. 다음 날에는 저절로 풀립니다. 만료 이벤트가 없습니다(gap 4).
- 형제 bury는 유효 `rev` 줄의 `bs`가 정합니다. 앱이 답변 시점에 preset 규칙을 평가해 씁니다. 읽는 쪽은 preset을 다시 평가하지 않습니다.
- undo로 `rev`가 취소되면 그 줄의 `bs`도 사라집니다.
- "오늘"은 읽는 장치가 자기 OS 시간대와 `rollover`로 계산합니다. 줄 안의 `day`는 쓴 시점의 날짜입니다. 시간대를 바꿔도 과거 `day`는 바뀌지 않습니다(M8).
- Anki의 queue 숫자(-2, -3)를 쓰지 않고 이름(`user`, `sched`)을 씁니다. 숫자 대응은 S02가 소스에서 확인합니다. 미검증입니다(O05).

### 7.6 동시 답변에서의 손실과 측정

두 장치가 동기화 전에 같은 카드를 답하면 두 줄이 모두 남습니다. 정렬상 늦은 줄의 `after`가 스케줄을 정합니다.

| 값 | 결과 |
|---|---|
| `reps`, `lapses`, counter, 이력 | 두 줄 모두 셉니다. |
| `ty`, `qu`, `due`, `ivl`, `left` | 늦은 줄의 값입니다. |
| `s`, `d` | 늦은 줄의 값입니다. 이른 줄의 stability와 difficulty는 스케줄에 반영되지 않습니다. |

- 이 손실을 막으려면 접기에서 스케줄러를 다시 돌려야 합니다. 7.1절에서 기각했습니다.
- 발생 빈도는 모르겠습니다. 미검증입니다.
- `pe`가 빈도를 잽니다. 접기에서 `forks` 목록에 카드, 줄, 직전 쓰기를 모읍니다. `forks`의 수를 sched 쓰기의 수로 나눈 값이 빈도입니다.
- 빈도가 높으면 14.4절의 절차로 `v` 2에서 rebase를 도입합니다. 기준값은 정하지 않았습니다. 측정 뒤에 정합니다(K8).

### 7.7 FSRS 파라미터 변경

- 파라미터를 바꿔도 기존 카드의 `after`는 바뀌지 않습니다. 다음 답변부터 새 파라미터를 씁니다(X5).
- 모든 카드를 새 파라미터로 다시 계산하려면 사용자가 명시적으로 실행합니다. 앱은 카드별 `ovr sched`(`why=resched`) 이벤트를 씁니다.
- 캐시에만 다시 계산한 값을 두는 방식은 금지합니다. 장치마다 상태가 갈라지기 때문입니다.
- 카드 2,000장이면 `ovr sched` 줄 약 330 byte × 2,000 = 약 0.66 MB입니다. 계산이고 줄 크기는 추정입니다.
- memory state가 없는 FSRS 카드는 답변 때 앱이 revlog 이력에서 계산합니다. 접기와 무관합니다(H16).

### 7.8 orphan 카드

- 이벤트의 card_key가 덱에 없으면 레지스터는 그대로 둡니다. 큐에서만 뺍니다(keep-if-history. V1 규칙 5).
- orphan 보고서는 `aliases.json`으로 이동을 따라간 뒤에도 없는 card_key를 모읍니다(H9). 접기가 alias를 먼저 해석합니다.
- 접기 함수는 덱을 모릅니다. orphan 목록은 별도 함수 `orphan_cards(state, deck_cards)`가 만듭니다.
- 이 함수는 `sched`, `susp`, `bury`, `flag`, 이력에 키가 있고 `deck_cards`에 없는 card_key를 정렬해 돌려줍니다. 태그는 note 단위라 제외합니다.
- 부모 덱 전파도 읽는 쪽이 넘기는 `subtree(deck)` 함수가 합니다. 이 함수는 `deck` 자신을 포함한 deck_id를 돌려줍니다.
- `subtree`를 주지 않으면 `new_studied`와 `review_studied`는 그 덱 한 개만 셉니다.
- 이벤트의 `cv`는 어느 덱 버전에서 쓴 줄인지 알려줍니다.

---

## 8. 재구축, 캐시, verify

### 8.1 용어

- 접기(fold)는 7.3절의 계산입니다. 스케줄러를 쓰지 않습니다.
- 재구축(rebuild)은 이벤트 파일에서 캐시를 처음부터 다시 만드는 일입니다.
- replay는 선택 검사입니다. 같은 장치의 연속 `rev`를 스케줄러로 다시 계산해 `after`와 비교합니다. 8.4절의 L3입니다.

### 8.2 재구축 절차

텍스트 다이어그램입니다.

```text
정상 경로
(B1 파일 읽기, 잘린 줄 제외) -> (B2 줄 검증) -> (B3 중복 제거 (장치, seq))
(B3) -> (B4 undo 취소 집합 계산) -> (B5 정렬 (ts, 장치, seq))
(B5) -> (B6 레지스터 접기) -> (B7 counter와 bury 파생)
(B7) -> (B8 캐시 기록과 digest 계산) -> (B9 verify 비교, 종료)
실패 경로
(B2) ..잘못된 줄..> (B10 격리 목록에 기록) -> (B3)
(B3) ..같은 키 다른 내용..> (B11 integrity 오류: 두 줄 제외) -> (B4)
(B9) ..digest 불일치..> (B12 전체 재구축) -> (B1)
노드 12개, 간선 14개 (정상 8, 실패 6)
```

Mermaid 다이어그램입니다.

```mermaid
flowchart TD
  B1["B1 파일 읽기, 잘린 줄 제외"] --> B2["B2 줄 검증"]
  B2 --> B3["B3 중복 제거 장치와 seq"]
  B3 --> B4["B4 undo 취소 집합 계산"]
  B4 --> B5["B5 정렬 ts, 장치, seq"]
  B5 --> B6["B6 레지스터 접기"]
  B6 --> B7["B7 counter와 bury 파생"]
  B7 --> B8["B8 캐시 기록과 digest 계산"]
  B8 --> B9["B9 verify 비교"]
  B2 -.->|"잘못된 줄"| B10["B10 격리 목록에 기록"]
  B10 --> B3
  B3 -.->|"같은 키 다른 내용"| B11["B11 integrity 오류: 두 줄 제외"]
  B11 --> B4
  B9 -.->|"digest 불일치"| B12["B12 전체 재구축"]
  B12 --> B1
```

핵심은 verify digest가 다르면 전체 재구축으로 돌아간다는 점입니다.

### 8.3 재구축 규칙

1. 캐시는 이벤트 파일과 덱 체크아웃의 순수 함수입니다. 버려도 되는 파일입니다(결정 4).
2. 캐시의 정수 card id는 전체 재구축 때 `sorted(card_key)` 순서의 1부터 시작하는 순번입니다. 카드 집합은 이벤트가 닿은 카드와 덱 체크아웃의 카드를 합친 것입니다. 증분 갱신은 옛 id를 유지하고 새 카드에 `max(id)+1`부터 줍니다. 한 번의 갱신 안에서 새 카드끼리의 순서는 정하지 않습니다. 전체 재구축이 번호를 다시 매깁니다. id는 그 캐시 안에서만 뜻이 있습니다. 파일, digest, 서버 메시지에 넣지 않습니다. 정렬, 무작위 큐, fuzz seed에 이 정수를 쓰지 않습니다(M2).
3. 큐의 무작위 순서와 fuzz seed는 `sha256(card_key + 날짜)`에서 얻습니다. Python `hash()`는 쓰지 않습니다(M2, CGM-g6).
4. 증분 갱신은 파일마다 `(size, 소비한 prefix의 sha256)`을 저장합니다. 파일이 그 prefix로 시작하면 새 완전한 줄만 읽습니다. 처음 보는 파일은 처음부터 읽습니다. prefix가 다르거나 저장된 파일이 사라졌으면 캐시 전체를 다시 만듭니다(B12, M2). 그 파일만 다시 읽지 않습니다. 이미 접은 그 파일의 줄이 `events` 표와 묶음 index에 있기 때문입니다. 이런 일은 파일을 덮어쓴 드문 경우에만 생깁니다. digest는 어느 쪽이든 같습니다.
5. 증분 갱신은 새 줄이 닿는 레지스터 묶음만 그 묶음의 모든 줄로 다시 접습니다. 새 줄의 정렬 키가 앞서는지는 따지지 않습니다. 묶음은 다섯 종류입니다.
   - 카드: `sched`, `susp`, `bury`, `flag`, 이력.
   - 노트: 태그.
   - 덱과 날짜: `ext`, 일일 counter.
   - `cfg` 키와 scope.
   - `app` 장치.

   형제 bury를 쓴 `rev`는 형제 카드의 묶음에도 닿습니다. 캐시가 줄마다 묶음 목록(index)을 가집니다. 취소 집합은 전역 값입니다. undo 줄만으로 다시 계산하고 범위가 바뀐 줄의 묶음도 다시 접습니다. `aliases.json`이 바뀌면 저장된 줄 전체를 다시 접습니다. 이때 파일은 읽지 않습니다. 같은 키에 내용이 다른 줄이 생기면 두 줄의 묶음을 모두 다시 접습니다. 10만 이벤트에서의 비용은 측정하지 않았습니다. 미검증입니다(K9).
6. 같은 키에 내용이 다른 줄이 둘이면 둘 다 접기에서 뺍니다. 학습자와 운영자에게 integrity 오류로 알립니다. 검증기가 병합 전에 막으므로 `main`에는 없어야 합니다.
7. 알 수 없는 `ovr` op, 알 수 없는 `cfg` 키, 알려진 `v`의 알 수 없는 `k`는 건너뜁니다. 건너뛴 수를 보고합니다. 새 `k`는 14.2절에 따라 `v`를 올리므로 정상 쓰기에서는 나오지 않습니다. 건너뛰는 것은 읽는 쪽의 방어입니다. 검증기는 알 수 없는 `k`를 `E_SCHEMA`로 거부합니다(V05). 알 수 없는 `v`는 `k`보다 먼저 판정합니다. 재구축을 멈추고 "앱 업데이트 필요"를 표시합니다(M4, 14절).
8. 캐시에는 `events` 표(파싱한 줄과 정렬 키), 레지스터 표, `deck_day` 표, `cfg` 표를 둡니다. 스키마는 `card-db-schema.md`를 다시 쓸 때 정합니다(결정 4, H10).
9. 파일 중간의 깨진 줄은 오류입니다. 그 줄 이후의 같은 파일은 제외하고 경보합니다. 마지막 줄의 LF 없는 조각만 "잘린 줄"로 무시합니다.

### 8.4 verify 수준

| 수준 | 이름 | 검사 | 실패 시 |
|---|---|---|---|
| L0 | 구조 | 경로 정규식, 파일 이름, UTF-8, LF, 줄 크기, 대소문자 중복(방어 검사) | `E_PATH`, `E_SCHEMA`, `E_SIZE` |
| L1 | 이벤트 | 스키마, `seq` 연속, `ts` 증가, 중복 키, undo 대상 존재 | `E_SEQ`, `E_TS`, `E_SCHEMA`, `E_FORMAT` |
| L2 | 재구축 동치 | 전체 재구축 digest와 증분 캐시 digest가 같음. 연속 두 번 재구축한 digest가 같음 | `E_CACHE`, `E_FORMAT`. 캐시 폐기 후 전체 재구축 |
| L3 | 스케줄러 replay (선택) | 같은 장치의 연속 `rev`를 스케줄러로 다시 계산해 `after`와 비교 | `W_REPLAY`. 경고만 |

로컬 verify의 코드 설명입니다. `E_CACHE`, `W_REPLAY`, `W_FOLD`는 로컬 전용입니다. 서버는 이 코드로 거부하지 않습니다.

- `E_CACHE`는 L2의 불일치와 손상된 캐시 파일입니다. 오류이고 종료 코드가 1입니다.
- `W_REPLAY`는 L3의 불일치입니다. 경고이고 종료 코드를 바꾸지 않습니다.
- `W_FOLD`는 접기가 본 문제입니다. integrity 오류, 두 번째 undo, 대상 없는 undo, 취소할 수 없는 줄의 undo입니다. L1이 같은 문제를 오류로 보고하므로 경고입니다.
- `E_FORMAT`은 현재 앱보다 새 이벤트 `v`입니다. L2에서는 재구축이 멈추고 "앱 업데이트 필요"를 냅니다.
- 같은 `(장치, seq)`가 두 줄이면 `seq`가 이어지지 않으므로 L1은 `E_SEQ`입니다.

verify CLI입니다. 형식은 아래와 같습니다.

```text
sunreeview verify [--level L0|L1|L2|L3] [--cache <캐시 파일>] [--repair] <records 폴더>
```

- `<records 폴더>`는 `events/<장치 id>/`를 가진 폴더입니다. 기본 수준은 L1입니다. 수준은 누적입니다.
- `--cache`는 선택입니다. 주면 L2가 그 캐시 파일을 전체 재구축과 비교합니다. 파일이 없거나 뒤처진 캐시는 위반이 아닙니다.
- `--cache`가 없으면 L2는 임시 폴더에서 파일을 조각으로 키우며 증분 캐시를 만들어 비교합니다. 입력 폴더는 바꾸지 않습니다.
- `--repair`는 `--cache`와 함께 씁니다. 잘못된 캐시를 지우고 전체 재구축합니다. `--repair`가 없으면 캐시 파일을 바꾸지 않습니다.
- 수리한 실행도 `E_CACHE`를 보고하므로 종료 코드는 1입니다. 다음 실행이 0입니다.
- 종료 코드는 위반이 없으면 0, 있으면 1, 사용법 오류는 2입니다. 경고는 종료 코드를 바꾸지 않습니다.
- L2의 "오늘" 비교는 실행 시점의 UTC 날짜를 씁니다.

digest 정의입니다.

- 입력은 일곱 종류 레코드의 canonical dump입니다. 카드별 `{sched, susp, bury, flag, reps, lapses}`, 노트별 태그, `cfg`, `app`, `ext`, `deck_day`, `deck_ms`입니다.
- `bury`는 레지스터 값 `{day, src}`를 그대로 넣습니다. 오늘에 따라 바뀌는 유효 bury는 넣지 않습니다.
- `deck_day`는 덱, 날짜, 구간(`new`, `review`, `learn`)별 답변 수입니다. `deck_ms`는 덱, 날짜별 `ms` 합계입니다.
- 7.3절 의사코드는 `learn` 구간 수도 셉니다. 그 수도 digest에 들어갑니다. 한도 계산에는 쓰지 않습니다. 7.3절과 7.5절의 "`ms`만 더합니다"는 한도 계산 기준의 말입니다.
- 캐시 표에서 읽은 digest와 접기 결과의 digest는 갱신마다 같아야 합니다(B9). 다르면 전체 재구축입니다.
- 각 레코드는 JSON 배열 한 줄입니다. 객체 키는 정렬하고 공백을 두지 않습니다.
- 문자열은 UTF-8 그대로 씁니다. ASCII 밖 문자는 이스케이프하지 않습니다. 따옴표, 역슬래시, 제어 문자는 JSON 규칙으로 이스케이프합니다.
- 부동소수는 소수점 아래 6자리로 반올림합니다. 끝의 0은 지우고, 지수 표기를 쓰지 않으며, 항상 `.`을 붙입니다. `-0.0`은 `0.0`입니다. 예: `2.5`, `3.0`. 이 규칙은 6.1절 규칙 8과 같습니다.
- `after`의 `s`, `d`, `dr`, `dec`는 파일에 정수로 적혀 있어도 부동소수로 씁니다.
- `after` 객체는 `ty`, `qu`, `due`, `ivl`, `fac`, `left`, `s`, `d`를 항상 씁니다. `dr`, `dec`, `lrt`, `pos`, `odue`는 값이 있을 때만 씁니다.
- 줄을 문자열 순서(코드포인트 순서)로 정렬합니다. 이 순서는 UTF-8 바이트 순서와 같습니다.
- 줄마다 UTF-8 바이트 뒤에 LF 한 바이트를 붙여 `sha256`에 차례로 넣습니다. 마지막 줄 뒤에도 LF가 있습니다. 결과는 소문자 hex 64자입니다.
- 레코드가 없으면 빈 입력의 `sha256`입니다.
- 카드 키는 `aliases.json`을 적용한 값입니다. 덱에만 있고 이벤트가 닿지 않은 카드는 넣지 않습니다.
- fork 목록과 진단(integrity, 두 번째 undo, 건너뛴 수)은 digest에 넣지 않습니다.
- "오늘"에 따라 달라지는 값(유효 bury, 오늘의 한도)은 digest에서 뺍니다. `today`를 인자로 받은 별도 dump로 비교합니다.

레코드 모양입니다.

```text
["card",<card_key>,{"bury":null|{"day":<날짜>,"src":"user"|"sched"},"flag":null|<int>,"lapses":<int>,"reps":<int>,"sched":null|<after>,"susp":null|<bool>}]
["tag",<note_id>,<태그 이름>,<bool>]
["cfg",<key>,<scope>,<값>]
["app",<장치 id>,<문자열>]
["ext",<deck_id>,<날짜>,{"new":<int>,"rev":<int>}]
["deck_day",<deck_id>,<날짜>,<구간>,<int>]
["deck_ms",<deck_id>,<날짜>,<int>]
```

오늘 dump는 같은 직렬화 규칙을 쓰고 digest에 넣지 않습니다. 줄 종류는 셋입니다.

```text
["queue",<card_key>,<큐>]
["limit",<deck_id>,{"new":<int>,"rev":<int>}]
["studied",<deck_id>,<구간>,<int>]
```

`queue`의 값은 `qu` 정수, `"suspended"`, `"buried-user"`, `"buried-sched"` 중 하나입니다. `limit`과 `studied`는 `today`와 같은 날짜의 값만 넣습니다.

L3는 스케줄러가 있을 때만 돕니다. 스케줄러는 `replay(이전 after, rev)`가 새 `after`를 돌려주는 함수입니다. 없으면 L3는 건너뜁니다. 지금 CLI에는 스케줄러가 없습니다.
부동소수는 차이의 절댓값이 허용 오차 + 5e-7 이하이면 같다고 봅니다. 5e-7은 6자리 반올림 여유입니다. 허용 오차의 임시 기본값은 0이고 인자로 바꿉니다.
최종 값은 oracle 측정 뒤에 정합니다(S13, 13절의 O09). 추측입니다: Rust f32와 Python f64 차이로 0은 너무 엄격할 수 있습니다. 미검증입니다.
L3가 불일치를 내는 정상 사례가 있습니다. L3는 아래 경우를 건너뜁니다.

- 한 카드에 `sched`를 쓴 장치가 둘 이상이면 그 카드의 모든 `rev`를 건너뜁니다. `rev`의 `after`와 `ovr sched`가 쓰기입니다.
- 이전 `after`가 있고 그 뒤 이번 `rev` 앞에 `cfg`의 `fsrs_params`, `fsrs`, `dr`가 바뀌었으면 이번 `rev`를 건너뜁니다. scope는 가리지 않습니다.
- `sched`가 `import`인 `rev`는 건너뜁니다.
- 취소된 줄은 비교에서 뺍니다.

L3의 불일치는 `W_REPLAY` 경고입니다.

### 8.5 verify 테스트 요구

1. 두 장치의 이력이 섞인 카드에서 도착 순서를 바꿔도 digest가 같습니다(7.4절).
2. undo와 연속 undo에서 counter와 `bs`와 `lk`가 복원됩니다.
3. 월 파일을 part로 나눠도 digest가 같습니다.
4. 잘린 줄이 있는 파일에서 재구축과 이어 쓰기가 성공합니다.
5. 같은 `(장치, seq)`에 다른 내용이 있으면 둘 다 빠지고 오류가 납니다.
6. 증분 캐시와 전체 재구축의 digest가 100개 무작위 순서 도착에서 항상 같습니다.

---

## 9. 장치 여러 개와 오프라인 동기화

### 9.1 로컬 레이아웃

데이터 디렉터리는 숫자 GitHub id별로 나눕니다. OS 사용자당 활성 학습자 프로필은 1개입니다(위임 12).

```text
<앱 데이터>/sunreeview/<github id>/
├─ deck/                       덱 저장소 mirror (읽기 전용)
├─ records/                    learners/<id>/ 의 로컬 복사본
│   ├─ profile.json
│   └─ events/<장치 id>/<YYYY-MM>[.pN].jsonl   내 장치는 쓰기, 다른 장치는 읽기 전용
├─ sync-state.json             파일별 전송 확인 오프셋과 봉인 오프셋. 확인 오프셋은 버려도 서버 상태에서 복구. 봉인한 장치 id의 목록은 로컬에만 있음
├─ cache.sqlite                버려도 되는 캐시
└─ lock                        writer 잠금
```

- 앱은 기록 저장소 전체를 clone하지 않습니다. 자기 학습자 폴더만 받습니다. 학습자 수가 늘어도 로컬 크기가 늘지 않습니다.
- 학습자 300명이면 `learners/` 전체의 원본은 연 약 8.5 GB입니다. 계산입니다. 줄 크기는 추정입니다(11.7절).
- 앱은 git 바이너리를 쓰지 않습니다. 프로필 P의 앱은 GitHub REST로 fork 브랜치에 씁니다. R(대안)의 앱은 릴레이에 업로드합니다.
- 서버 상태는 `learner/<id>` 브랜치 tip의 학습자 폴더입니다. 아직 `main`에 병합되지 않은 줄도 포함합니다.

### 9.2 장치별 월 파일

- 장치마다 자기 폴더 `events/<장치 id>/`에만 씁니다. 같은 파일을 두 장치가 고치는 일이 없습니다(결정 1, GA-f14).
- 다른 장치의 파일은 읽기 전용으로 받습니다. 쓴 적 없는 경로를 쓰지 않습니다.
- 새 장치는 먼저 서버의 모든 장치 파일을 받아 캐시를 만든 뒤 쓰기 시작합니다. 첫 답변이 최신 상태 위에서 이뤄집니다.
- 장치 수 상한은 학습자당 32개입니다. 장치 갈림 회전이 늘 수 있어 넉넉히 잡았습니다. 추측입니다: 정상 사용에서는 5개 미만입니다.

### 9.3 동기화 주기와 배치

| 항목 | 기본값 | 근거 |
|---|---|---|
| 전송 시점 | 앱을 열 때 1회, 앱을 닫을 때 1회, '지금 동기화' 버튼. Anki 방식입니다. | 2026-12-17 결정 |
| 병합 지연 | 보낸 PR의 병합은 약 40분 이상 늦을 수 있습니다. 실제 GitHub에서 `*/10` 예약 실행의 간격이 약 39분이었습니다(표본 1개). 운영자는 '지금 검증 실행'으로 앞당깁니다. | 2026-12-17 spike (`docs/spike/github-contract-p.md` K3) |
| 주기 동기화 | 선택 설정이며 기본은 꺼짐입니다. 분 단위이고 최소 5분입니다. | 2026-12-17 결정 |
| 로그인·동의 전 | 어떤 시점에도 요청을 보내지 않습니다. 기본은 로컬만입니다. | 2026-12-17 결정 |
| 처음 로그인 때 기존 기록 | 함께 보냅니다(기본). '지금부터만'을 고르면 기존 줄을 봉인합니다. | 2026-12-17 결정 |
| 한 요청의 크기 | 2,000줄 또는 512 KiB 중 작은 쪽 | 결정 |
| 재시도 | 지수 backoff(1, 2, 4, 8, 16초)에 ±50% 지터. 5회 | 결정. AP-p5 |
| 재시도 소진 | 다음 주기까지 대기. 학습은 계속됩니다. | 결정 |
| 최소 간격 | 같은 학습자는 60초 | 결정. AP-c23 |
| 종료 순서 | 창을 닫을 때 최종 전송이 끝난 뒤 로컬 서버를 멈춥니다. 제한 시간은 12초입니다. 실패해도 종료합니다. | R-pkg-13. 2026-12-17 결정 |

### 9.4 동기화 절차 (프로필 공통)

1. writer 잠금을 쥐고 현재 part를 flush합니다.
2. `get_state()`로 서버 상태를 받습니다. P는 fork 브랜치의 트리 조회입니다. R(대안)은 릴레이 `GET /v1/state`입니다.
3. 서버의 `profile`을 확인합니다. `sync.enabled`가 false이거나 `sync.epoch`가 로컬보다 크면 10.3절의 봉인으로 갑니다.
4. 내 장치 파일마다 서버 파일이 내 파일의 바이트 prefix인지 `(size, sha256)`로 비교합니다.
5. 일치하면 꼬리(서버 size 이후 바이트)를 보냅니다.
6. 일치하지 않으면 "장치 갈림"입니다. 9.6절로 갑니다.
7. 서버가 수락하면 `sync-state.json`의 오프셋을 갱신합니다. 쓸 때는 임시 파일, fsync, rename 순서를 지킵니다.
8. 서버에 있고 내게 없는 다른 장치의 줄을 받아 캐시를 갱신합니다. 받은 파일은 서버 바이트로 통째로 바꿉니다. 마지막 LF 뒤 조각은 버립니다.
9. 같은 꼬리를 다시 보내도 서버가 "이미 적용됨"으로 응답합니다. 전송은 멱등입니다.

내 장치 파일이 서버에만 있으면 그것도 갈림입니다. 추측입니다: 봉인한 장치 id의 확인 오프셋은 서버 파일 크기와 같아 서버에서 복구할 수 있습니다. 어느 id가 봉인되었는지는 로컬에만 있습니다. 그 기록을 잃으면 봉인한 줄이 다시 올라갈 수 있습니다.

텍스트 다이어그램입니다.

```text
정상 경로
(S1 잠금 획득, 파일 flush) -> (S2 서버 상태 조회) -> (S3 접두사 비교)
(S3) --일치--> (S4 꼬리 전송) -> (S5 결과 확인)
(S5) --수락--> (S6 오프셋 갱신, 종료)
실패 경로
(S2) ..네트워크 오류..> (F4 큐 유지, 다음 주기까지 대기)
(S2) ..sync 꺼짐 또는 epoch 상승..> (F5 미전송 줄 봉인, 종료)
(S3) ..불일치..> (F1 장치 갈림: 새 장치 id, 미전송 줄 이동) -> (S4)
(S5) ..409, 429 또는 5xx..> (F2 재시도 대기: Retry-After 또는 지터 backoff) -> (S2)
(S5) ..422 또는 426 거부..> (F3 오류 코드 표시, 재시도 없음, 로컬 줄 유지)
(F2) ..5회 소진..> (F4)
간선: S1-S2, S2-S3, S3-S4, S4-S5, S5-S6 (정상 5)
      S2-F4, S2-F5, S3-F1, F1-S4, S5-F2, F2-S2, S5-F3, F2-F4 (실패 8)
노드 11개, 간선 13개 (정상 5, 실패 8)
```

Mermaid 다이어그램입니다.

```mermaid
flowchart TD
  S1["S1 잠금 획득, 파일 flush"] --> S2["S2 서버 상태 조회"]
  S2 --> S3["S3 접두사 비교"]
  S3 -->|"일치"| S4["S4 꼬리 전송"]
  S4 --> S5["S5 결과 확인"]
  S5 -->|"수락"| S6["S6 오프셋 갱신, 종료"]
  S2 -.->|"네트워크 오류"| F4["F4 큐 유지, 다음 주기까지 대기"]
  S2 -.->|"sync 꺼짐 또는 epoch 상승"| F5["F5 미전송 줄 봉인, 종료"]
  S3 -.->|"불일치"| F1["F1 장치 갈림: 새 장치 id, 미전송 줄 이동"]
  F1 --> S4
  S5 -.->|"409, 429 또는 5xx"| F2["F2 재시도 대기: Retry-After 또는 지터 backoff"]
  F2 --> S2
  S5 -.->|"422 또는 426 거부"| F3["F3 오류 코드 표시, 재시도 없음, 로컬 줄 유지"]
  F2 -.->|"5회 소진"| F4
```

핵심은 서버 파일이 내 파일의 prefix이면 꼬리를 보낸다는 점입니다. prefix가 아니면 장치 갈림으로 처리합니다.

### 9.5 push 거절 시 fetch와 재시도

| 거절 사유 | 프로필 R (대안) | 프로필 P (확정) |
|---|---|---|
| 서버 쪽 파일이 앞으로 나아감 | 릴레이가 `409 E_STALE`과 현재 상태를 돌려줍니다. 앱은 9.4절의 4단계부터 다시 합니다. | fork 브랜치 ref 갱신이 거절됩니다(`force=false`). 앱은 tip을 다시 읽고 그 tip 위에 내 장치 파일만 덮어 새 commit을 만듭니다. |
| 일시 오류 (5xx, 429) | `Retry-After`를 따릅니다. | 같음 |
| 검증 거부 (4xx) | 재시도하지 않습니다. 오류 코드를 보여줍니다. | PR의 코멘트를 읽어 오류 코드를 보여줍니다. |

규칙입니다.

1. P에서 앱은 REST로 commit을 만듭니다. 로컬 commit 이력이 없어 rebase도 없습니다. ref 갱신이 거절되면 tip을 다시 읽고 그 위에 내 장치 파일만 덮어 새 commit을 만듭니다. R(대안)에서는 409 `E_STALE`을 받으면 서버 상태(`GET /v1/state`)를 다시 읽고 내 장치 파일의 append 조각만 다시 보냅니다.
2. 덮어쓰는 파일은 내 장치 경로(`events/<내 장치 id>/`)와 `profile.json`뿐입니다. 다른 장치 경로의 낡은 사본을 덮어쓰면 데이터를 잃습니다(GA-f21의 첫 시도 실패).
3. 서버 쪽에서 git 라이브러리를 쓸 때 지킬 규칙입니다. `porcelain.rebase`는 쓰지 않습니다(GA-f18, GA-f19). `ref_status`가 None이 아니면 실패로 봅니다(GA-f22). push 뒤에 항상 fetch합니다(F8, F9, R-git-4).
4. 재시도는 5회입니다. 9.3절의 표를 따릅니다.

### 9.6 장치 갈림 (장치 id 중복)

원인은 데이터 디렉터리 복사, 백업 복원, 가상 머신 복제입니다. 두 설치가 같은 장치 id로 서로 다른 줄을 씁니다(M3, R-git-15).
감지는 9.4절 4단계의 prefix 비교입니다. 서버 파일이 내 파일의 prefix가 아니면 갈림입니다. 서버 파일이 내 파일보다 길어도 갈림입니다. 백업 복원이 이 경우입니다. 그대로 이어 쓰면 서버에 있는 `seq`를 다시 쓰기 때문입니다. 서버 파일이 LF로 끝나지 않아도 갈림입니다. 내 파일의 마지막 LF 뒤 조각은 비교에서 뺍니다. 내 줄이 모두 서버에 있으면 미전송 줄은 0개입니다. 그래도 갈림 파일이 하나라도 있으면 새 장치 id를 만들고 옛 파일을 서버 내용으로 바꿉니다.

처리 절차입니다.

1. 내 파일과 서버 파일의 가장 긴 공통 줄 prefix를 찾습니다.
2. 공통 prefix 뒤의 내 줄이 "미전송 줄"입니다.
3. 새 장치 id를 만듭니다. 갈림 파일이 하나라도 있으면 모든 월 파일의 미전송 줄을 새 장치 폴더로 옮깁니다. `seq`를 1부터 다시 매깁니다. `ts`는 그대로입니다. 새 줄은 `ts`로 월 파일을 고릅니다.
4. 옮긴 줄 안의 `undo.tgt`와 `pe`는 새 `seq`로 고칩니다. 옮긴 줄이 가리키는 대상은 두 갈래입니다.
   - 이미 전송한 줄을 가리키는 `pe`는 그대로 둡니다.
   - 대상이 `rev`나 `ovr`가 아닌 미전송 `undo`는 효과가 없으므로 버립니다.
   - 이미 전송한 `rev`나 `ovr`를 취소하는 미전송 `undo`는 옛 장치 줄을 `td`로 가리킵니다(6.6절 규칙 3). 대상 줄을 복사하지 않습니다.
   - 서버에 이미 같은 대상의 `undo`가 있으면 옮길 `undo`를 버립니다. 대상이 이미 취소되어 효과가 같고 `double_undo` 경고만 늘기 때문입니다.
5. 새 줄을 쓴 뒤에 옛 장치 파일을 서버 파일과 같은 바이트로 되돌립니다. 서버에 없는 옛 파일은 지웁니다. 서버의 줄은 다른 설치가 쓴 것입니다. 되돌리기는 임시 파일, flush, rename 순서입니다.
6. 이후 새 장치 id로 계속 씁니다. 옛 장치 id에는 다시 쓰지 않습니다. 앱은 새 장치 id를 기억합니다. 저장 위치는 `sync-state.json` 밖입니다. 그 파일은 버릴 수 있기 때문입니다. 정확한 위치는 아직 정하지 않았습니다.

갈림 처리는 writer를 닫은 뒤 잠금을 새로 쥐고 합니다. 9.4절 1단계에서 잠금을 쥔 writer를 먼저 닫아야 합니다.
새 줄을 먼저 디스크에 쓰므로 중단되어도 줄을 잃지 않는 것이 설계 의도입니다. 같은 새 장치 id로 다시 실행하면 빠진 부분만 채웁니다.
갈림 감지는 9.4절 4단계, 처리는 이 절입니다. 단위 시험(T13)은 있으나 두 설치의 실제 동기화 시험과 중단 시험은 없습니다.
이 절차의 끝에서 끝까지 동작은 미검증입니다(F7, K7).
서버 쪽 검증기도 같은 사고를 막습니다. append-only와 `seq` 연속 규칙이 어긋난 파일을 거부하기 때문입니다(V06, V07).
초안 C의 `token_sha256`은 쓰지 않습니다. prefix 비교로 같은 감지를 하며 비밀 보관이 필요 없습니다.

### 9.7 `merge=union`에 의존하지 않기

| 사실 | 근거 |
|---|---|
| 같은 파일을 두 곳에서 고치면 기본 병합은 충돌 표식을 파일에 씁니다. | GA-f14 |
| `merge=union`은 충돌은 없애지만 줄 순서가 `ts` 순이 아닙니다. | GA-f14 |
| 같은 줄이 이웃이 다르면 중복되고, 잘린 줄은 다음 줄과 붙을 수 있습니다. | GA-f15 |
| 속성 파일이 병합 대상 브랜치에 없으면 union이 적용되지 않습니다. | GA-f15 |
| dulwich의 rebase는 `merge=union`을 무시합니다. | GA-f18 |

계약의 규칙입니다.

1. 충돌 회피는 장치별 파일이 맡습니다.
2. `.gitattributes`는 `merge=binary`입니다. 같은 파일에서 충돌하면 조용히 합치지 않고 실패합니다.
3. 읽는 쪽은 `(ts, 장치 id, seq)`로 정렬하고 `(장치, seq)`로 중복을 제거합니다. 같은 키에 다른 내용은 오류입니다(F3).
4. `merge=union`을 켜지 않습니다. 켜도 안전망일 뿐입니다.

### 9.8 시계, 일시 중지, 장치 폐기

- 시계 오차는 6.2절의 `ts` 규칙을 따릅니다.
- 동기화를 끈 동안 쓴 줄은 전송하지 않습니다. 10.3절에 있습니다.
- 장치를 더 쓰지 않아도 파일은 남습니다. 폐기 절차가 없습니다. 운영자는 폴더를 지우지 않습니다. 이력이 학습자의 기록이기 때문입니다.

---

## 10. 동의, 탈퇴, 삭제

### 10.1 동의

1. 첫 로그인 뒤 동의 화면을 보여줍니다. 수집 항목을 `consent.items`와 같은 말로 나열합니다(결정 2.1).
2. 화면에 실제 이벤트 한 줄 샘플을 보입니다(R-prior-2).
3. 누가 보는지 적습니다. P는 "인터넷의 누구나"입니다(R-fork-1, F11). 이 경고를 화면의 가장 위에 눈에 띄게 둡니다. 경고는 접어 두지 않습니다. R(대안)은 "운영자와 릴레이 운영자"입니다.
4. 한국어와 영어를 함께 제공합니다(위임 11, 위임 12).
5. 동의하지 않으면 오프라인 학습만 합니다. `profile.json`을 만들지 않고 전송하지 않습니다(결정 2.1).
6. 동의하면 `profile.json`을 쓰고 첫 전송을 합니다. 동의 버전과 시각이 들어갑니다.
7. 수집하지 않는 항목은 카드 본문 수정, 자유 입력, 장치 이름, 위치, IP입니다. 줄 스키마가 구조로 막습니다(6.1절).
8. 전송 전 미리보기는 서버 오프셋 이후의 바이트를 그대로 보여줍니다(결정 2.3).
9. R(대안)의 릴레이는 요청 IP를 볼 수 있습니다. 결정 2는 IP를 수집하지 않는다고 했습니다. 릴레이 접속 로그에서 IP를 뺍니다. 호스트별 설정 가능 여부는 미검증입니다(위임 7, S14).
10. 미성년자 규칙은 정하지 않았습니다. 임시 안전장치로 미성년자를 등록하지 않습니다(위임 11, gap 7).
11. P의 화면에는 다음을 함께 밝힙니다. 학습 기록은 공개 저장소의 git 이력에 영구히 남습니다. 삭제를 요청해도 공개 clone과 fork 사본에서는 지울 수 없습니다(10.6절). `public_repo` 범위는 학습자의 모든 공개 저장소에 쓰기를 줍니다(위임 7).
12. R(대안)의 화면에는 "이 앱은 당신의 저장소에 접근하지 않습니다"를 쓸 수 있습니다. 추측입니다: 토큰 동작을 시험하지 않았습니다(위임 7).

### 10.2 공유 상태 기계

텍스트 다이어그램입니다.

```text
정상 경로
[K0 미동의: 오프라인만] --T1 동의--> [K1 동기화 켜짐]
[K1] --T2 끄기--> [K2 동기화 꺼짐]
[K2] --T3 다시 켜기: epoch 증가, 새 장치 id--> [K1]
[K1] --T4 동의 버전 상승--> [K3 동의 갱신 필요]
[K3] --T5 재동의--> [K1]
[K1] --T7 삭제 요청--> [K4 삭제 요청됨]
[K4] --T9 운영자 erase 성공--> [K5 삭제 완료]
[K5] --T12 재가입--> [K0]
실패 경로
[K3] ..T6 재동의 거절..> [K2]
[K2] ..T8 삭제 요청..> [K4]
[K4] ..T10 요청 철회..> [K2]
[K4] ..T11 erase 실패, 재시도..> [K4]
상태 6개, 전이 12개 (정상 8, 실패 4)
```

Mermaid 다이어그램입니다.

```mermaid
stateDiagram-v2
  state "K0 미동의: 오프라인만" as K0
  state "K1 동기화 켜짐" as K1
  state "K2 동기화 꺼짐" as K2
  state "K3 동의 갱신 필요" as K3
  state "K4 삭제 요청됨" as K4
  state "K5 삭제 완료" as K5
  K0 --> K1: T1 동의
  K1 --> K2: T2 끄기
  K2 --> K1: T3 다시 켜기 (epoch 증가, 새 장치 id)
  K1 --> K3: T4 동의 버전 상승
  K3 --> K1: T5 재동의
  K3 --> K2: T6 재동의 거절
  K1 --> K4: T7 삭제 요청
  K2 --> K4: T8 삭제 요청
  K4 --> K5: T9 운영자 erase 성공
  K4 --> K2: T10 요청 철회
  K4 --> K4: T11 erase 실패, 재시도
  K5 --> K0: T12 재가입
```

K4의 `profile.json`은 `sync.enabled`가 false인 파일입니다. T7은 `sync`를 `{enabled: false, epoch: E, at}`로 쓰고 `rev`를 올립니다. `epoch`는 그대로입니다. T8은 이미 꺼져 있으므로 파일을 쓰지 않습니다. T10 뒤는 K2이고 다시 켜려면 T3을 씁니다.

K4와 K5는 `profile.json`에 저장하지 않습니다. K4는 삭제 요청 기록이 정합니다. K5는 roster의 `erased`가 정합니다.

K3에서 삭제를 요청하려면 먼저 T6으로 K2에 갑니다. 그다음 T8을 합니다. 앱은 두 단계를 한 조작으로 묶을 수 있습니다. 전이는 12개 그대로입니다.

### 10.3 탈퇴 (동기화 끄기)

원칙은 둘입니다. 끄면 이후 기록은 전송되지 않습니다(결정 2.4). 끈 시점에 전송하지 못한 줄은 영구히 전송하지 않습니다.

끄기 절차입니다.

1. 학습자가 끕니다. 대화상자는 미전송 줄 N개를 보여줍니다. 기본값은 "보내지 않고 끄기"입니다. "지금 보내고 끄기"도 고를 수 있습니다.
2. 앱은 `profile.json`에 `sync = {enabled: false, epoch: E, at}`를 쓰고 `rev`를 올려 전송합니다. 이 전송에 이벤트 줄은 없습니다.
3. 서버는 `sync.enabled`가 false인 동안 `events/**` 쓰기를 `E_SYNC_OFF`로 거부합니다(V13). `profile.json` 쓰기는 허용합니다.
4. 앱은 각 장치 파일의 "서버 확인 오프셋 이후"를 봉인합니다. 봉인한 바이트는 다시는 보내지 않습니다. `sync-state.json`에 기록합니다.
5. 끈 동안의 이벤트는 로컬 장치 파일에 계속 씁니다. 로컬 캐시는 봉인한 줄도 접습니다. 학습자의 로컬 상태는 완전합니다.

켜기 절차입니다.

1. 앱은 `profile.json`에 `sync = {enabled: true, epoch: E+1, at}`를 씁니다.
2. 이 장치는 새 장치 id를 만들어 거기에 씁니다. 봉인한 파일은 읽기 전용 로컬 기록으로 남습니다.
3. 새 장치 id를 쓰는 이유는 `seq` 연속 규칙입니다. 봉인한 줄이 서버에 없어도 서버의 V07을 깨지 않습니다.
4. 같은 학습자의 다른 장치는 다음 상태 조회에서 `epoch`가 로컬보다 큰 것을 봅니다. 그 장치도 자기 미전송 줄을 봉인하고 새 장치 id로 시작합니다.
5. 다른 장치의 미전송 줄도 보내지 않는 이유는 학습자가 끄는 순간 철회 의사를 밝혔기 때문입니다. 대가는 그 장치의 낡은 스케줄입니다.

한계입니다.

- 서버는 정직하지 않은 앱이 봉인 규칙을 어기는 것을 막지 못합니다. 학습자는 자기 데이터의 소유자입니다. 위협으로 보지 않습니다.
- 끄는 동안의 복습은 다른 장치의 상태에 반영되지 않습니다. 수용합니다.
- 오프라인에서 끄면 서버에는 `enabled: true`가 남습니다. 운영자는 "공유 중지"가 아니라 "알 수 없음"을 봅니다. 이 한계를 받아들입니다.
- 학습자가 봉인한 줄을 나중에 올리고 싶으면 별도 내보내기를 씁니다. 이 계약은 그 경로를 정하지 않습니다.
- 첫 제출은 epoch 1 이상이면 받습니다(5.3절). 동의 뒤 오프라인에서 끄고 켠 학습자가 처음 올리면 epoch가 2 이상입니다. 서버는 이를 받습니다. 소유자가 2026-12-17에 이 규칙을 정했습니다(CI-42 후속). 0이하는 `E_SCHEMA`로 거부합니다.

### 10.4 운영자 화면의 상태

| 상태 | 판정 | 표시 |
|---|---|---|
| 동기화 중 | roster `active`, `sync.enabled` true, 마지막 병합이 `stale_days` 이내 | 마지막 병합 시각 |
| 공유 중지 | `sync.enabled` false | "sharing paused" |
| 알 수 없음 | `sync.enabled` true인데 마지막 병합이 `stale_days`보다 오래됨 | "unknown". 학습하지 않은 것으로 읽지 않습니다. |
| 승인 대기 | roster에 없음 | "pending" |
| 동의 갱신 필요 | `consent.version`이 `min_consent`보다 낮음 | "consent outdated" |
| 삭제됨, 중지 | roster `erased` 또는 `paused` | "erased" 또는 "paused" |

- 이 구분은 H7과 R-fork-5의 요구입니다. 데이터가 없는 것을 "학습하지 않음"으로 읽지 않습니다.
- 모든 화면에 "자기 보고" 표시를 합니다(R-fork-9).
- `login_alias`는 신뢰하지 않는 입력입니다. 이스케이프해서 렌더링합니다(H8).

### 10.5 삭제 요청 처리

P와 R에서 같은 연산 `erase(learner_id)`를 씁니다. 도구 이름 `sunreeview-admin erase`는 제안입니다.

요청 경로는 프로필마다 다릅니다.

| 프로필 | 요청 경로 |
|---|---|
| P (확정) | 학습자가 기록 저장소에 `erase-request` 이슈를 엽니다. 운영자가 이슈 작성자 id를 확인합니다. |
| R (대안) | 릴레이의 `POST /v1/erasure`. 릴레이가 토큰의 숫자 id를 확인하고 운영자에게 알립니다. 운영자가 실행합니다. |

추측입니다: P의 이슈 기반 요청은 설계안입니다. 이슈 작성자 id를 workflow가 신뢰할 수 있는지는 미검증입니다. 두 프로필 모두 실제 삭제는 운영자가 확인한 뒤 실행합니다.

P에서 삭제는 `main`의 현재 파일과 이후 이력에만 효력이 있습니다. 이미 공개된 이력은 지울 수 없습니다. 학습자에게 이 점을 동의 화면과 삭제 요청 화면에서 알립니다(10.1절).

순서가 중요합니다. 추측입니다: 학습자 브랜치가 남아 있으면 다음 병합이 지운 폴더의 파일을 되살릴 수 있습니다. 실험하지 않았습니다. 그래서 roster 표시와 브랜치 삭제를 폴더 삭제보다 먼저 합니다.

텍스트 다이어그램입니다.

```text
정상 경로
[E0 삭제 요청 수신] -> [E1 요청자 id 확인] --일치--> [E2 roster를 erased로 표시, learner 브랜치 삭제]
[E2] -> [E3 learners/id/ 삭제 commit, erasure-log 기록] -> [E4 이력 삭제 요구 여부 판단]
[E4] --요구함--> [E5 history rewrite와 force-push] -> [E6 완료 보고와 한계 고지]
[E4] --요구 없음--> [E6]
실패 경로
[E1] ..불일치..> [E7 거부하고 기록]
[E5] ..재작성 실패..> [E8 중단: 릴레이와 검증기 정지 유지, 운영자 알림]
노드 9개, 간선 9개 (정상 7, 실패 2)
```

Mermaid 다이어그램입니다.

```mermaid
flowchart TD
  E0["E0 삭제 요청 수신"] --> E1{"E1 요청자 id 확인"}
  E1 -->|"일치"| E2["E2 roster를 erased로 표시, learner 브랜치 삭제"]
  E2 --> E3["E3 learners/id/ 삭제 commit, erasure-log 기록"]
  E3 --> E4{"E4 이력 삭제 요구 여부 판단"}
  E4 -->|"요구함"| E5["E5 history rewrite와 force-push"]
  E4 -->|"요구 없음"| E6["E6 완료 보고와 한계 고지"]
  E5 --> E6
  E1 -.->|"불일치"| E7["E7 거부하고 기록"]
  E5 -.->|"재작성 실패"| E8["E8 중단: 릴레이와 검증기 정지 유지, 운영자 알림"]
```

세부 규칙입니다.

| 단계 | 규칙 |
|---|---|
| E1 | R은 릴레이가 토큰으로 `GET /user`의 id를 확인합니다. P는 운영자가 이슈 작성자 id를 확인합니다. |
| E2 | roster의 `status`를 `erased`로 바꿉니다. 이후 V12가 이 id의 제출을 거부합니다. R이면 `learner/<id>` 브랜치를 지웁니다. P이면 열린 PR을 닫고, 학습자가 fork의 브랜치를 지우도록 앱이 안내합니다. |
| E3 | `erasure-log/<id>.json`에 요청 시각과 처리 시각만 남깁니다. 기록 내용은 남기지 않습니다. 앱은 로컬 학습 기록을 지울지 학습자에게 묻습니다. |
| E5 | R은 릴레이를 멈추고 `git filter-repo --path learners/<id> --invert-paths`로 이력을 다시 씁니다. `main`을 force-push하고 모든 `learner/*` 브랜치를 `main`에서 다시 만듭니다. P는 같은 방법으로 `main`을 다시 쓰고 학습자 앱이 브랜치를 `main` 기준으로 다시 만들게 합니다. |
| E5 의무 | 이력 삭제가 의무인지는 결정 11이 정합니다. 이 계약은 정하지 않습니다. |

`erasure-log/<id>.json` 예시입니다. 값은 형식 설명용입니다.

```json
{"format_version": 1, "github_id": 1234567, "requested_at": "2026-12-20T03:00:00Z", "processed_at": "2026-12-20T09:10:00Z", "history_rewritten": false}
```

- 이벤트에 자유 텍스트가 없습니다. 삭제 범위는 `learners/<id>/` 폴더로 닫힙니다(결정 2.2).
- 삭제 뒤 같은 id가 다시 가입하면 운영자가 `status`를 `active`로 되돌립니다. 새 동의와 새 장치 id로 시작합니다. 옛 로컬 기록을 올릴지는 학습자가 정합니다. 기본값은 올리지 않는 것입니다.

### 10.6 삭제의 한계

| 위치 | 삭제 후에도 남는 것 | 근거 |
|---|---|---|
| 기록 저장소 `main`의 git 이력 | 과거 commit의 `learners/<id>/` | 결정 2.5 |
| 운영자의 로컬 clone, 백업, 미러 | 이력 전체 | AP-p1 |
| P의 공개 clone과 다른 fork 사본 | 전부. 지울 수 없습니다. 삭제 요청은 이 사본에 닿지 않습니다. | R-fork-1 |
| P의 PR 참조(`refs/pull/*`) | 병합된 PR의 commit | 추측입니다: 미검증 |
| P의 학습자 fork | 학습자 본인만 지울 수 있습니다. fork 삭제 뒤에도 fork network 안에서 읽힐 수 있습니다. | R2K-K15. 초안 C의 인용이며 직접 읽지 않았습니다. |
| GitHub 서버의 접근 불가 객체 | 얼마나 오래 남는지 모르겠습니다. 미검증입니다. | K4 |
| 운영자의 캐시와 집계 뷰 | SQLite 캐시. 재구축으로 지웁니다. | 결정 4 |
| R(대안)의 릴레이 큐와 접속 로그 | 운영자가 폐기하면 삭제됩니다. | 11.4절 |

삭제 기한, 이력 삭제 의무, 미성년자 규칙은 열린 항목입니다. 결정 11을 기다립니다.

### 10.7 동의 갱신

- 수집 항목이 늘면 `course.json`의 `min_consent`를 올립니다.
- 학습자가 새 동의를 하기 전까지 앱은 K3 상태입니다. 동기화하지 않습니다. 로컬 학습은 계속합니다.
- 서버는 `consent.version`이 `min_consent` 이상인 `profile.json`과 함께 온 이벤트만 받습니다. 아니면 `E_CONSENT`입니다.
- 검사 순서는 V13입니다. profile이 없으면 `E_CONSENT`, 동기화가 꺼져 있으면 `E_SYNC_OFF`, 그다음 동의 버전과 항목을 봅니다.
- P와 R에서 같습니다.

---

## 11. 전송 계층

확정(2026-12-17, 사용자 지시): 프로필 P(공개 운영자 리포와 학습자 fork). 서버(릴레이)는 없습니다. 프로필 R은 대안으로 남긴 기록입니다(11.4절). 프로필 C는 후보에서 제외됐습니다. 번호는 바꾸지 않았습니다. 11.4절이 R(대안), 11.5절이 P(확정)입니다.

### 11.1 두 프로필의 공통 계약

| 항목 | 공통 값 |
|---|---|
| 폴더와 이벤트 형식 | 4절과 6절 그대로 |
| 학습자 브랜치 | `learner/<숫자 GitHub id>`. 기록 저장소 `main`에서 갈라집니다. 한 학습자에 하나이며 계속 씁니다(결정 1 후속). |
| 검증 모듈 | `tools/validate.pyz`(소스는 `src/sunreeview/validator/`). 릴레이와 Actions가 같은 코드를 씁니다. 코드는 `main`의 것만 신뢰합니다(AP-c19). |
| 병합 방식 | merge commit. squash와 rebase를 쓰지 않습니다(AM-C15). |
| 병합 확인 | 검증한 head `sha`를 병합 요청에 고정합니다(VA-C26). |
| commit 신원 | author와 committer는 `<id>+<login>@users.noreply.github.com`. 검증기는 이 값을 믿지 않습니다(R-git-9, VA-C10). |
| 학습자 신원 | GitHub 숫자 id. P는 PR 작성자에서 얻고 앱은 `GET /user`로 자기 id를 압니다. R(대안)은 토큰의 `GET /user`에서 얻습니다. |
| 인증 | device flow. client_secret이 필요 없습니다(AP-c31, AP-c32). |
| 토큰 갱신 | 쓰기 전에 만료를 확인하고 갱신합니다. 2027-01-05 이후 신규 앱의 access 토큰은 8시간입니다(AP-c29, AP-c30). |

병합된 PR은 끝납니다. 그래서 "장기 PR 1개"는 성립하지 않습니다. 브랜치는 장기이고, P에서는 병합마다 새 PR이 필요합니다. R(대안)에는 PR이 없습니다(접근 경로 조사의 auto-merge conclusion).
결정 1 후속의 "동기화마다 PR을 열지 않는다"는 P에서 "열린 PR이 있는 동안 push가 그 PR을 갱신한다"로 풀어 씁니다.

merge commit을 쓰는 이유입니다.

- 장기 브랜치에 squash는 맞지 않습니다. 공식 문서도 장기 브랜치에는 merge commit을 권합니다(AM-C15).
- merge commit은 `--no-ff`입니다(AM-C14).
- 로컬 시뮬레이션에서 merge commit은 4라운드 동안 충돌이 0건이었습니다. squash는 2라운드부터 충돌했습니다. 미검증 시뮬레이션입니다(AM-C28).
- 병합 뒤 학습자 브랜치를 리셋하거나 지우지 않습니다.
- 운영자는 `main`의 `learners/` 안의 파일을 고치지 않습니다. 가공 결과는 `learners/` 밖에 둡니다.

### 11.2 검증 규칙

입력은 (기준 트리, 변경, 작성자 id, 수신 시각)입니다. 하나라도 실패하면 거부합니다(fail-closed).

| ID | 규칙 | 거부 코드 | 근거 |
|---|---|---|---|
| V01 | 변경 경로가 아래 정규식 둘 중 하나와 일치합니다. 대소문자 중복(방어 검사, 4.2절 규칙 2), `..`, 학습자 폴더 밖(roster, course, `.github/**`, `tools/**`)을 거부합니다. | `E_PATH` | 결정 3, VA-C7 |
| V02 | 경로의 id가 작성자 숫자 id와 같습니다. P는 PR의 `user.id`와 `head.repo.owner.id`가 같은 값이고 `learners/<id>/` 폴더 id와도 같습니다. R(대안)은 `GET /user`의 id입니다. ghost 사용자는 거부합니다. | `E_AUTHOR` | H8, VA-C11, AP-m1 |
| V03 | 파일 모드는 100644뿐입니다. 삭제, 이름 변경, 심볼릭 링크(120000), 서브모듈(160000)을 거부합니다. | `E_PATH` | VA-C29 |
| V04 | UTF-8, BOM 없음, CR 없음(CRLF와 홀로 있는 CR 모두), LF로 끝남. 줄 크기는 V10이 봅니다. | `E_SCHEMA` | 6.1절 |
| V05 | 줄이 6절 스키마를 통과합니다. 알 수 없는 키, 열거값 밖의 값, `cfg` 표 밖의 키를 거부합니다. | `E_SCHEMA` | 6절, 결정 2.2 |
| V06 | 기존 파일은 기준 바이트의 prefix입니다. 기준 파일은 LF로 끝납니다. | `E_APPEND` | 결정 3.4 |
| V07 | `seq`가 장치별로 1부터 연속입니다. part 경계를 넘어 이어집니다. 구멍을 허용하지 않습니다. | `E_SEQ` | M7 |
| V08 | `ts`가 장치별 엄격 증가이고 하한과 상한(수신 + 10분) 안입니다. | `E_TS` | 6.2절 |
| V09 | `undo`의 대상이 규칙(6.6절)을 지킵니다. 대상이 없는 undo도 거부합니다(규칙 7). 한 장치의 줄 흐름 안에서 대상 하나에 undo 하나입니다. 다른 장치와의 겹침은 거부하지 않습니다. | `E_SCHEMA` | M1 |
| V10 | 한도 표(11.3절)를 지킵니다. | `E_SIZE` | R-git-11, AP-c23 |
| V11 | `profile.json`이 스키마를 통과하고 `github_id`가 폴더 id와 같습니다. `rev`는 저장된 값보다 커야 합니다. `sync.epoch`는 5.3절 규칙을 지킵니다. 검사 순서는 `github_id`, `rev`, `sync.epoch`입니다. | `E_SCHEMA`. `rev`가 크지 않으면 `E_STALE` | 5.3절 |
| V12 | roster `active`이면 자동 병합합니다. 목록에 없으면 `enrollment_mode`를 따릅니다. `paused`와 `erased`는 거부합니다. | `E_ROSTER`, `E_ERASED` | 결정 3.3 |
| V13 | 새 이벤트는 서버의 `profile`(또는 같은 제출의 `profile`)이 아래 네 검사를 차례로 통과할 때만 받습니다. 첫째, `profile`이 없으면 `E_CONSENT`입니다. 둘째, `sync.enabled`가 false이면 `E_SYNC_OFF`입니다. 셋째, `consent.version`이 `min_consent`보다 낮으면 `E_CONSENT`입니다. 넷째, `consent.items`가 아홉 항목을 모두 담지 않으면 `E_CONSENT`입니다. 새 학습자의 첫 제출에는 동의가 담긴 `profile.json`이 있어야 합니다. | `E_CONSENT`, `E_SYNC_OFF` | 결정 2.1 |
| V14 | `v`가 `course.json`의 `v_max` 이하이고 `format_version`이 같습니다. | `E_FORMAT` | 14절 |
| V15 | 한 제출에 학습자 id가 하나입니다. | `E_AUTHOR` | 초안 B의 V17 |
| V16 | 표시만 합니다. 비정상 패턴을 보고서에 적습니다. 거부하지 않습니다. | (표시) | 결정 3.5 |
| V17 | 2026-12-18 결정. 명단에 없는 작성자가 `enrollment_mode` `open` 코스에 보낸 PR은 `learners/<자기 id>/join.json`(`{"v":1,"sig":"<128자리 16진수>"}`)이 있고, `course.json`의 `join_public_key`로 `sunreeview-join:v1:<숫자 id>`의 Ed25519 서명을 검증할 수 있어야 합니다. 맞으면 검증기가 `roster.yml`에 `status: active` 항목을 덧붙이는 commit을 `main`에 먼저 만들고(기본 `GITHUB_TOKEN`, 별도 시크릿 없음) 그 뒤 PR을 병합합니다. 학습자 수 상한은 없습니다. `closed`이고 `join.json`이 있으면 `E_ENROLL_CLOSED`입니다. 명단에 있는 학습자의 `join.json`은 모양만 봅니다. 코멘트에 서명이나 코드를 쓰지 않습니다. | `E_ENROLL_CODE`, `E_ENROLL_CLOSED`. 모양이 틀리면 `E_SCHEMA` | 결정 문서 2026-12-18 |

V01의 정규식입니다.

```text
^learners/(?P<id>[1-9][0-9]{0,15})/profile\.json$
^learners/(?P<id>[1-9][0-9]{0,15})/events/[di]-[a-z2-7]{12}/[0-9]{4}-(0[1-9]|1[0-2])(\.p([2-9]|[1-9][0-9]))?\.jsonl$
```

V16의 예시 패턴입니다. 임계값은 추측입니다: 하루 `rev` 3,000건 초과, 하루 100건 넘는 `rev`의 평균 `ms`가 500 미만입니다. 실제 분포를 측정하지 않았습니다.

검증 흐름입니다.

텍스트 다이어그램입니다.

```text
정상 경로
(V0 변경 수신) -> (V1 작성자 id와 경로) -> (V2 roster, 동의, sync 상태)
(V2) -> (V3 append-only와 줄 스키마) -> (V4 seq, 시계, 상한)
(V4) -> (V5 병합: head sha 고정) -> (V6 main 반영 완료)
실패 경로
(V1) ..불일치..> (F1 거부: 규칙 id와 코드 보고)
(V2) ..미등재..> (F2 보류: 운영자 승인 대기)
(V2) ..erased, paused, 동의 미달, sync 꺼짐..> (F1)
(V3) ..위반..> (F1)
(V4) ..위반..> (F1)
(V5) ..head 변경 (P: 409)..> (F3 재검증 1회) -> (V1)
(V5) ..병합 충돌 (P: 405)..> (F1)
노드 10개, 간선 14개 (정상 6, 실패 8)
```

Mermaid 다이어그램입니다.

```mermaid
flowchart TD
  V0["V0 변경 수신"] --> V1{"V1 작성자 id와 경로"}
  V1 -->|"일치"| V2{"V2 roster, 동의, sync 상태"}
  V2 -->|"통과"| V3{"V3 append-only와 줄 스키마"}
  V3 -->|"통과"| V4{"V4 seq, 시계, 상한"}
  V4 -->|"통과"| V5{"V5 병합: head sha 고정"}
  V5 -->|"성공"| V6["V6 main 반영 완료"]
  V1 -.->|"불일치"| F1["F1 거부: 규칙 id와 코드 보고"]
  V2 -.->|"미등재"| F2["F2 보류: 운영자 승인 대기"]
  V2 -.->|"erased, paused, 동의 미달, sync 꺼짐"| F1
  V3 -.->|"위반"| F1
  V4 -.->|"위반"| F1
  V5 -.->|"head 변경 (P: 409)"| F3["F3 재검증 1회"]
  F3 --> V1
  V5 -.->|"병합 충돌 (P: 405)"| F1
```

- 검증기는 PR이나 요청의 코드를 실행하지 않습니다. 변경을 데이터로만 읽습니다(VA-C4).
- 신뢰할 수 없는 값(브랜치명, 파일명)은 `run:`에 직접 넣지 않고 환경변수로 넘깁니다(VA-C28).
- 이 규칙은 자유 텍스트를 막지만 은닉 채널은 막지 못합니다. 예를 들어 card_key 16자는 임의 정보를 담을 수 있습니다. 추측입니다: 교육 맥락에서 위협 동기는 낮습니다(결정 3).
- 서명 커밋은 요구하지 않습니다. 기록은 자기 보고입니다(결정 3.1, R-fork-9).

### 11.3 한도와 거부 코드

한도 표입니다. 값은 `course.json`의 `limits`로 운영자가 바꿉니다. 모든 수치는 추측입니다. 실측하지 않았습니다.

| 한도 | 기본값 | 근거 |
|---|---|---|
| 줄 | 4,096 byte(LF 포함) | 6.1절 |
| 이벤트 part 파일 | 크기가 `limits.part_bytes + limits.line_bytes`(기본 524,288 + 4,096 = 528,384 byte) 이상이면 `E_SIZE`입니다. writer는 기본값에서 524,288 byte 미만으로 씁니다(6.9절). | R-git-11 |
| `profile.json` | 4,096 byte | 5.3절 |
| 학습자당 장치 수 | 32 | 9.2절 |
| 한 번의 제출 | 10,000줄, 4 MiB | 결정 |
| 학습자 폴더 총량 | 134,217,728 byte(128 MiB) | 11.7절. 약 4.7년치입니다. |
| 승인 대기 학습자의 브랜치 | 262,144 byte(256 KiB) | 스팸 방지용 임의값 |
| `ts` 상한 | 수신 시각 + 600,000 ms(10분) | 6.2절, V08 |

P는 HTTP 코드를 쓰지 않습니다. 검증기가 라벨(`rejected`, `pending-approval`)과 코드 목록 코멘트로 알립니다. 코드 이름은 같습니다.

PR 한도 근거입니다. PR files API는 최대 3,000개 파일을 줍니다(VA-C17). 이 계약의 제출은 장치 폴더 몇 개와 `profile.json`뿐이라 한도에 닿지 않습니다.

거부 코드입니다.

| 코드 | 뜻 | HTTP(프로필 R, 대안) |
|---|---|---|
| `E_AUTH` | 토큰이 없거나, 만료됐거나, 이 앱이 발급한 토큰이 아닙니다. | 401 |
| `E_ROSTER` | 명단에서 `paused`이거나 `closed` 모드에서 명단에 없습니다. | 403 (대기는 202) |
| `E_ERASED` | 삭제된 학습자입니다. | 403 |
| `E_ENROLL_CODE` | `open` 코스인데 `join.json`이 없거나 가입 코드 서명이 맞지 않습니다(V17). 프로필 P만 씁니다. | (없음) |
| `E_ENROLL_CLOSED` | 명단에 없는 학습자가 가입 서명을 보냈는데 코스가 `closed`입니다(V17). 프로필 P만 씁니다. | (없음) |
| `E_PATH`, `E_AUTHOR` | 경로나 작성자가 규칙에 어긋납니다. | 422 |
| `E_SCHEMA`, `E_SEQ`, `E_TS`, `E_SIZE`, `E_APPEND` | 내용이 규칙에 어긋납니다. 줄 번호와 필드를 알려줍니다. | 422 |
| `E_CONSENT`, `E_FORMAT` | `E_CONSENT`는 profile이 없거나, 동의 버전이 낮거나, 동의 항목이 아홉 개를 다 담지 않습니다(V13). `E_FORMAT`은 형식 버전이 맞지 않습니다. | 426 |
| `E_SYNC_OFF` | 학습자가 동기화를 껐습니다. | 403 |
| `E_STALE` | 서버 상태가 앞서 나갔습니다. `profile.json`의 `rev`가 저장된 값보다 크지 않을 때도 씁니다. 다시 조회하면 됩니다. | 409 |
| `E_BUSY` | 서버가 바쁘거나 한도에 걸렸습니다. | 429, 503 |

### 11.4 프로필 R: 비공개 운영자 리포와 GitHub App 릴레이 (대안으로 남긴 기록: 구현은 하되 쓰지 않음)

대안으로 남긴 기록입니다(2026-12-17, 프로필 P 확정으로 대체). 구현은 하되 쓰지 않습니다. `relay/*` 코드는 선택 기능입니다. 릴레이 서버 API, 접근 로그의 IP, 호스팅 규칙은 이 절에 있고 지우지 않았습니다. 검증 모듈 `relay/validate.py`는 P의 검증기가 재사용합니다.

구성입니다.

| 부품 | 내용 |
|---|---|
| GitHub App | 운영자 소유. 기록 저장소에 Contents 쓰기와 Metadata 읽기. 덱 저장소에 Contents 읽기(AP-c35). |
| 릴레이 서버 | App의 개인 키를 보관합니다. 클라이언트에 키를 주지 않습니다(AP-c38). |
| 학습자 앱 | device flow로 GitHub App 사용자 토큰을 받습니다. 릴레이에만 보냅니다. 토큰은 신원 증명용이고 저장소 권한이 없습니다(AP-c33, AP-c34). |
| 학습자 권한 | 기록 저장소에 없음. 초대 수락이 필요 없습니다(AP-m6). |

릴레이 API입니다.

| 메서드와 경로 | 용도 | 응답 |
|---|---|---|
| `GET /` | 소스 링크와 commit 문자열(AGPL 안전장치. 위임 11) | 200 |
| `GET /v1/course` | `course.json` | 200 |
| `GET /v1/state` | 내 학습자 상태: 명단 상태, `profile`, 장치별 파일 `(path, size, sha256)`, 마지막 병합 시각 | 200 |
| `GET /v1/file?path=...&from=N` | 내 학습자 폴더의 파일 바이트. 다른 학습자 경로는 거부합니다. | 200 |
| `POST /v1/sync` | 파일별 base와 append 조각, 선택적으로 `profile` | 200, 202, 401, 403, 409, 422, 426, 429, 503 |
| `POST /v1/erasure` | 삭제 요청. 운영자에게 알립니다. | 202 |
| `GET /v1/deck/<repo>/archive?ref=<sha>` | 비공개 덱 스냅샷(tar.gz) | 200 |

`POST /v1/sync` 본문 예시입니다.

```json
{
  "format_version": 1,
  "files": [
    {
      "path": "events/d-k3q7x2m6a4tb/2026-12.jsonl",
      "base": {"size": 1520, "sha256": "<base 바이트의 sha256 hex 64자>"},
      "append": "<LF로 끝나는 JSONL 조각>"
    }
  ],
  "profile": null
}
```

성공 응답입니다. `merged`는 `done`, `queued`, `pending` 중 하나입니다.

```json
{"accepted": {"events/d-k3q7x2m6a4tb/2026-12.jsonl": {"size": 4890}}, "merged": "queued"}
```

거부 응답입니다.

```json
{"code": "E_SCHEMA", "path": "events/d-k3q7x2m6a4tb/2026-12.jsonl", "line": 12, "detail": "unknown key"}
```

처리 순서입니다.

1. 토큰이 이 앱이 발급한 것인지 앱 자격으로 확인합니다. `GET /user`만으로는 어느 앱의 토큰인지 알 수 없습니다(AP-m5). 확인 endpoint는 미검증입니다(S10).
2. `GET /user`의 `id`를 학습자 id로 씁니다.
3. 서버 clone의 `main`에서 `roster.yml`과 `course.json`을 읽습니다.
4. 공통 검증 모듈(V01-V16)로 검증합니다. 입력은 base 바이트와 append 조각입니다.
5. 통과하면 `learner/<id>` 브랜치에 commit을 씁니다.
6. 명단이 `active`이고 마지막 병합 뒤 `merge_interval_s`가 지났으면 `main`에 `git merge --no-ff`를 합니다. 아니면 병합을 미룹니다.
7. 명단에 없으면 브랜치에만 씁니다. 병합하지 않고 `202 pending`을 돌려줍니다.
8. 배치 flush 때 변경된 모든 ref를 한 번의 `git push`로 올립니다.
9. 응답에 새 오프셋을 담습니다.

구현 요건입니다.

1. 쓰기는 하나의 직렬 큐로 처리합니다. 요청 사이를 1초 이상 둡니다(AP-c24, AP-p5).
2. 큐는 디스크에 둡니다. 서버가 죽어도 받은 요청이 남습니다(AP-p13).
3. 앱이 보낸 base 오프셋 덕분에 같은 요청을 다시 받아도 한 번만 적용됩니다.
4. 설치 토큰은 약 1시간짜리입니다. 토큰 문자열 길이나 형식을 가정하지 않습니다. 새 형식 `ghs_APPID_JWT`가 2026-04-27부터 배포되고 있습니다(AP-c35, AP-m7).
5. 사용자 토큰을 저장하지 않고 로그에 남기지 않습니다. 추측입니다: 필요한 기간은 요청 1건입니다(위임 7).
6. 접근 로그에 IP를 남기지 않습니다(결정 2, 위임 12). 호스트별 설정 가능 여부는 미검증입니다(S14).
7. `main`의 이전 tip을 기억합니다. 병합 전에 그 tip이 현재 `main`의 조상인지 확인합니다. 아니면 병합을 멈추고 운영자에게 알립니다. force-push와 이력 변조를 알아채는 장치입니다. 초안 B의 아이디어입니다.
8. 서버는 git 바이너리를 써도 됩니다. 최종 사용자 설치 문제가 없습니다(GAV).
9. 병합 충돌이 나면 `merge --abort`하고 그 학습자만 건너뜁니다. 운영자가 건너뛴 브랜치 수를 요약으로 봅니다(초안 B의 규칙. AM-C13이 병합 API의 충돌 응답을 설명합니다).

왜 REST로 학습자별 commit을 만들지 않고 서버 clone과 배치 push를 쓰는지는 11.7절에 계산이 있습니다.

실패 경로입니다.

| 상황 | 처리 |
|---|---|
| 토큰 불량 | `E_AUTH`. 앱은 device flow를 다시 진행합니다. |
| 명단 밖 | 브랜치에만 씁니다. 202 pending. 운영자가 명단에 추가하면 다음 flush에서 병합합니다. |
| 검증 실패 | 422와 코드. 브랜치에 쓰지 않습니다. 앱은 같은 요청을 재시도하지 않습니다. |
| `push` 거절(`main`이 움직임) | 서버가 fetch하고 병합을 다시 합니다. 5회까지 합니다. 계속 실패하면 큐에 남깁니다. |
| GitHub 장애 | 큐에 남깁니다. 앱에는 202를 돌려줍니다. |
| 릴레이 장애 | 앱이 로컬 큐에 쌓고 재시도합니다. 학습은 계속됩니다. |

텍스트 다이어그램입니다.

```text
정상 경로
(R1 학습자 앱) -e1 POST /v1/sync-> (R2 릴레이 인증)
(R2) -e2 토큰과 roster 통과-> (R3 검증기)
(R3) -e3 통과: 브랜치 commit-> (R4 learner 브랜치 commit)
(R4) -e4 roster 안: merge commit-> (R5 main merge commit)
(R5) -e5 배치 push-> (R6 push)
(R6) -e6 ack 오프셋-> (R1)
실패 경로
(R4) ..e7 roster 밖: 병합 생략, 202..> (R6)
(R2) ..e8 401 또는 403..> (R7 거부 응답)
(R3) ..e9 422..> (R7)
(R6) ..e10 push 거절 또는 한도..> (R8 재시도 큐)
(R8) -e11 재시도-> (R6)
(R1) ..e12 릴레이 장애..> (R9 로컬 outbox 유지: ack 전까지 삭제 안 함)
(R9) -e13 재시도: 지터 backoff-> (R2)
노드 9개, 간선 13개 (정상 6, 실패 7)
```

Mermaid 다이어그램입니다.

```mermaid
flowchart LR
  R1["R1 학습자 앱"] -->|"e1 POST sync"| R2["R2 릴레이 인증"]
  R2 -->|"e2 토큰과 roster 통과"| R3["R3 검증기"]
  R3 -->|"e3 통과: 브랜치 commit"| R4["R4 learner 브랜치 commit"]
  R4 -->|"e4 roster 안: merge commit"| R5["R5 main merge commit"]
  R5 -->|"e5 배치 push"| R6["R6 push"]
  R6 -->|"e6 ack 오프셋"| R1
  R4 -.->|"e7 roster 밖: 병합 생략, 202"| R6
  R2 -.->|"e8 401 또는 403"| R7["R7 거부 응답"]
  R3 -.->|"e9 422"| R7
  R6 -.->|"e10 push 거절 또는 한도"| R8["R8 재시도 큐"]
  R8 -->|"e11 재시도"| R6
  R1 -.->|"e12 릴레이 장애"| R9["R9 로컬 outbox 유지: ack 전까지 삭제 안 함"]
  R9 -->|"e13 재시도: 지터 backoff"| R2
```

프로필 R의 성질입니다.

- 학습자는 기록 저장소를 읽거나 쓸 권한이 없습니다. 다른 학습자 폴더를 볼 수 없습니다. 결정 2.6이 성립합니다(AP-c7, AP-c33).
- 무료 비공개 리포에는 branch protection, rulesets, auto-merge가 없습니다(AP-c9, AP-c10, AP-c16). 쓰는 주체가 릴레이와 운영자뿐이라서 이 공백이 문제가 되지 않습니다.
- 운영자는 정기 미러를 둡니다. 릴레이 오류나 운영자 실수에 대비합니다(AP-p1).
- 서버를 운영해야 합니다. 이것이 대가입니다. 호스팅 선택은 닫혔습니다. 서버를 두지 않습니다(decisions.md).
- 학습자가 collaborator가 아니므로 write collaborator의 상호 열람 문제가 없습니다(AP-c7).
- 브랜치는 5,000개 권장 한도가 있습니다(AP-c23). 학습자 5,000명 이상이면 다시 설계합니다.

### 11.5 프로필 P: 공개 운영자 리포와 학습자 fork의 장기 브랜치 (확정, 2026-12-17, 사용자 지시)

확정(2026-12-17, 사용자 지시): 프로필 P. 서버가 없습니다. 앱은 모두 각자의 컴퓨터에서만 돕니다. 로컬 학습은 로그인 없이 됩니다. 로그인은 동기화에만 필요합니다.

사용자는 기록이 공개되는 대가를 보고 골랐습니다. 결정 11(법적 검토)은 열려 있습니다. 미성년자 등록 금지(위임 11)는 그대로입니다. 동의 화면의 공개 경고는 필수입니다(10.1절).

구성입니다.

| 부품 | 내용 |
|---|---|
| 기록 저장소 | 공개. Actions를 씁니다. 공개 저장소의 표준 러너는 무료입니다(VA-C31). |
| 학습자 fork | 학습자 계정의 fork. 장기 브랜치 `learner/<id>` 하나를 씁니다. |
| 학습자 앱 | OAuth App의 device flow 사용자 토큰(`public_repo`, `client_id`만 사용하고 secret 없음)으로 fork 브랜치에 GitHub REST로 commit을 씁니다. PR을 열거나 갱신합니다(위임 7). git 바이너리는 필요 없습니다. |
| 검증기 | `main`의 workflow와 `tools/validate.pyz`. PR의 코드는 실행하지 않습니다. |
| 운영자 앱 | 저장소를 pull해 대시보드만 보입니다. 쓰지 않습니다. Actions가 막히면 같은 검증기를 로컬에서 돌려 병합하는 대체 경로를 둡니다. |

P의 미검증 항목입니다. 구현은 가짜 GitHub 서버로 시험하고, 실제 GitHub 확인은 spike에서 합니다(`docs/spike/github-contract-p.md`).

| 항목 | 내용 | 확인 방법 |
|---|---|---|
| S8 | `public_repo`만으로 fork 생성과 PR 생성이 되는지. 안 되면 `repo` 범위로 올립니다. | 임시 계정 |
| VA-C35 | 병합된 PR의 같은 브랜치에서 새 PR을 열 수 있는지. 안 되면 브랜치를 `main` tip에서 다시 만들고 자기 파일을 덮어씁니다. | 임시 저장소 |
| S12 | 교사 게시용 임시 askpass로 토큰이 Keychain에 남지 않는지 | 로컬 시험 |
| K1 | 병합 API의 `sha` 고정 동작과 `merge-async` | 임시 저장소 |
| K2 | 공개 repo ruleset의 우회 목록에 `GITHUB_TOKEN`이 들어가는지 | 임시 저장소 |
| K3 | `schedule`의 실제 지연과 60일 비활성화 | 1주일 관찰 |
| VA-C33 | `pull_request_target` 허용 정책을 Free 플랜에서 만들 수 있는지 | 임시 저장소 |
| CG-C37 | `schedule` 폴러가 `GITHUB_TOKEN`으로 fork PR을 병합할 수 있는지 | 임시 저장소 |
| 가정 | fork 생성 직후 브랜치 생성까지의 지연과 `merge-upstream`의 필요 여부. 코드는 `ASSUMPTION(S8)` 주석으로 표시하고 한 모듈에 가둡니다. | 임시 계정 |

미검증 항목은 확인 전까지 가정입니다. 코드는 `api_base`를 주입받고 실제 GitHub를 호출하지 않는 시험으로만 검증합니다.

쓰기 경로입니다.

1. 첫 동기화 때 앱이 기록 저장소를 fork합니다. `default_branch_only`로 만듭니다. fork 준비를 기다립니다(R-fork-3).
2. `main`의 tip에서 `learner/<id>` 브랜치를 만듭니다.
3. 동기화마다 앱이 REST Git Data API로 blob을 만듭니다. `base_tree`를 쓰는 tree를 만들고 commit을 만든 뒤 ref를 `force=false`로 갱신합니다. 기록 저장소 전체를 clone하지 않습니다.
4. 열린 PR이 없으면 `main`을 향한 PR을 엽니다. 열린 PR이 있으면 push가 PR을 갱신합니다.
5. 병합된 PR은 끝납니다. 병합마다 새 PR을 엽니다. 이 동작이 실패하면 앱이 브랜치를 `main` tip에서 다시 만들고 자기 파일을 덮어씁니다(VA-C35).

검증기입니다.

1. 트리거는 `schedule`(최소 5분 간격)이 기본입니다(AP-c20). `pull_request_target`은 공개 저장소에서 2026-12-02부터 기본 차단입니다(VA-C5). 이벤트 정책으로 허용되면 선택적 가속으로 씁니다. 정책을 Free 플랜에서 설정할 수 있는지는 미검증입니다(VA-C33).
2. `schedule`은 지연되거나 누락될 수 있습니다. 시간 보장이 없습니다. 검증기는 멱등이어야 합니다(AP-m2).
3. 공개 저장소의 scheduled workflow는 60일간 활동이 없으면 자동 비활성화됩니다(VA-C27, AM-m1). 운영자가 정기 활동을 만들어야 합니다.
4. 작성자 id는 PR의 `user.id`와 `head.repo.owner.id`가 같은 값인지로 확인합니다. `github.actor_id`는 `schedule`에서 PR 작성자가 아닙니다(AP-m1).
5. 변경 파일 목록과 내용은 API로 읽어 데이터로만 검증합니다. PR 브랜치의 workflow나 스크립트를 실행하지 않습니다(AP-c19, VA-C4).
6. append-only는 `main`의 파일과 head의 파일을 바이트 비교합니다.
7. 통과하면 PR 병합 API를 `merge_method=merge`로 호출합니다. `sha`에 검증한 head sha를 넣습니다. 불일치하면 409입니다(VA-C26). 비동기 병합 API(`merge-async`)가 권장됩니다(VA-m1). 어느 쪽을 쓸지 미검증입니다(K1).
8. `GITHUB_TOKEN`으로 병합하면 다른 workflow가 연쇄 실행되지 않습니다. 의도한 동작입니다(AP-c21).
9. workflow 파일을 포함한 PR은 V01이 거부합니다. `GITHUB_TOKEN`은 workflow 파일 push 권한이 없을 수 있습니다(AM-m4).

실패 경로입니다.

| 상황 | 처리 |
|---|---|
| fork 브랜치 ref 갱신 거절(non-fast-forward) | 앱이 tip을 다시 읽고 그 tip 위에 내 장치 파일만 덮어 새 commit을 만듭니다. |
| 검증 위반 | 라벨 `rejected`와 코드 목록 코멘트. PR은 열린 채입니다. 앱이 읽고 앞으로 고치는 commit을 push합니다. 검증은 트리 diff 기준이어서 앞으로 고쳐도 통과합니다. |
| 명단 밖 | 라벨 `pending-approval`. 운영자가 명단에 추가하면 다음 sweep에서 재검증합니다. |
| 병합 충돌 | 운영자가 `learners/<id>/`를 건드린 경우에만 생깁니다. 앱이 브랜치를 `main`에서 다시 만들고 자기 파일을 덮어씁니다. |
| Actions 지연 | PR이 열린 채 기다립니다. 앱은 PR 상태를 폴링해 "대기 중"으로 보여줍니다. |
| fork 삭제 | 앱이 다시 fork하고 로컬 사본에서 보냅니다. 병합 전 변경은 로컬에서 복원합니다(R-fork-8). |

텍스트 다이어그램입니다.

```text
정상 경로
(P1 학습자 앱) -e1 REST commit-> (P2 fork learner 브랜치)
(P2) -e2 PR 열기 또는 갱신-> (P3 PR)
(P3) -e3 검증기 실행-> (P4 검증기)
(P4) -e4 통과: merge commit, sha 고정-> (P5 병합)
(P5) -e5 main 갱신-> (P6 운영자 main)
(P5) -e6 merged 확인: 오프셋 갱신-> (P1)
실패 경로
(P2) ..e7 ref 갱신 거절: tip 재조회 후 재시도..> (P1)
(P4) ..e8 위반: rejected 라벨과 코멘트..> (P7 거부 상태)
(P4) ..e9 명단 밖: pending 라벨..> (P8 대기 상태)
(P7) ..e10 코멘트를 읽고 앞으로 수정 commit..> (P1)
(P8) -e11 명단 추가 후 재검증-> (P4)
노드 8개, 간선 11개 (정상 6, 실패 5)
```

Mermaid 다이어그램입니다.

```mermaid
flowchart LR
  P1["P1 학습자 앱"] -->|"e1 REST commit"| P2["P2 fork learner 브랜치"]
  P2 -->|"e2 PR 열기 또는 갱신"| P3["P3 PR"]
  P3 -->|"e3 검증기 실행"| P4["P4 검증기"]
  P4 -->|"e4 통과: merge commit, sha 고정"| P5["P5 병합"]
  P5 -->|"e5 main 갱신"| P6["P6 운영자 main"]
  P5 -->|"e6 merged 확인: 오프셋 갱신"| P1
  P2 -.->|"e7 ref 갱신 거절: tip 재조회 후 재시도"| P1
  P4 -.->|"e8 위반: rejected 라벨과 코멘트"| P7["P7 거부 상태"]
  P4 -.->|"e9 명단 밖: pending 라벨"| P8["P8 대기 상태"]
  P7 -.->|"e10 코멘트를 읽고 앞으로 수정 commit"| P1
  P8 -->|"e11 명단 추가 후 재검증"| P4
```

프로필 P의 성질입니다.

- 기록 저장소가 공개입니다. 학습 기록은 공개 저장소의 git 이력에 영구히 남습니다. 학습 기록을 누구나 읽습니다. 다른 학습자의 폴더도 읽습니다. 결정 2.6이 성립하지 않습니다(R-fork-1, H6, AP-c5).
- 동의 화면의 가장 위에 "인터넷의 누구나 읽을 수 있다"와 "삭제해도 이력에서 지울 수 없다"를 눈에 띄게 쓰고 샘플 줄을 보여줍니다(R-prior-2, 10.1절).
- 서버가 없습니다. 운영 부담은 Actions와 운영자의 명단 관리입니다.
- 공개 저장소에서는 Free 플랜에서도 ruleset과 protected branch를 쓸 수 있습니다(AP-c9, AP-c10). `main`의 force-push와 삭제를 막는 데 씁니다. 병합 주체(`GITHUB_TOKEN`)가 우회 목록에 들어가는지는 시험하지 않았습니다. 미검증입니다(K2).
- 덱 저장소도 공개여야 합니다(3.2절).
- 삭제 요청의 효과가 약합니다. 공개 clone과 fork가 남습니다(10.6절).
- `public_repo`는 학습자의 모든 공개 저장소에 쓰기를 줍니다. 동의 화면과 README에 밝힙니다(위임 7).
- 학습자가 fork의 덱 파일을 고쳐도 V01이 `learners/<id>/` 밖 변경을 거부해서 `main`에 반영되지 않습니다(위임 10).
- 운영자가 조직이면 P의 OAuth App은 새 조직의 기본 제한을 받습니다(AP-c37, 위임 7).

### 11.6 프로필 비교

| 항목 | 프로필 R (대안) | 프로필 P (확정) |
|---|---|---|
| 기록 저장소 가시성 | 비공개 | 공개 |
| 학습자 간 읽기 격리 | 있음 | 없음 |
| 학습자 권한 | 없음 | 자기 fork 쓰기, `public_repo` |
| 쓰기 경로 | 릴레이 | fork REST와 PR |
| 검증 위치 | 릴레이 | `main`의 Actions (`schedule`) |
| 병합 | 서버 `git merge --no-ff` | PR 병합 API (`merge`, `sha` 고정) |
| 서버 운영 | 필요 | 불필요 |
| `main` 보호 | 쓰기 주체가 둘뿐 | 공개 repo ruleset (미검증) |
| 병합 지연 | `merge_interval_s` 기본 3,600초 | sweep 간격. 추측입니다: 기본 15분 |
| 삭제 요청 | 이력 재작성이 실효 있음 | 공개 복사본이 남음 |
| 인증 | GitHub App 사용자 토큰(신원 증명만) | OAuth App 사용자 토큰 |
| 실학습자 데이터 | 결정 11 뒤 | 공개 동의가 필요하고 미성년자는 등록하지 않음 |
| 폴더와 이벤트 형식 | 같음 | 같음 |

두 프로필은 `course.json`의 `transport` 값만 다릅니다. 같은 기록 저장소를 R에서 P로 바꾸려면 저장소를 공개로 바꿔야 합니다. 이 프로젝트는 처음부터 P로 시작하므로 이 경고는 R 기록을 옮길 때만 해당합니다. 공개로 바꾸면 이미 쌓인 이력이 모두 공개됩니다. 되돌릴 수 없습니다. 이 점을 운영자에게 경고합니다.
P에서 R로 바꾸면 이미 공개된 이력은 clone과 fork에 남습니다. 비공개로 바꿔도 지워지지 않습니다.

### 11.7 용량과 한도 계산

크기 모델입니다. 줄 크기는 6.8절 예시에서 어림한 값입니다. 손으로 만든 예시이므로 실제 평균은 모르겠습니다. 미검증입니다(K11).

| 줄 종류 | 줄 크기 추정 |
|---|---|
| `rev` (`after`와 `pe` 포함) | 약 380-400 byte. 초안 A가 비슷한 예시 줄을 센 값 349-366 byte에 `pe` 약 25 byte를 더했습니다. |
| `ovr tag` | 약 120 byte |
| `ovr sched` | 약 330 byte |
| `cfg` | 약 90 byte |

계산입니다. `rev`를 390 byte, 하루 200회로 가정합니다.

| 항목 | 값 | 근거 |
|---|---|---|
| 하루 | 78,000 byte | 390 × 200 |
| 학습자 1명의 연간 원본 | 약 28.5 MB | 78,000 × 365 |
| 월 | 약 2.3 MB. part 5개 | 78,000 × 30 ÷ 524,288 |
| 학습자 128 MiB 한도에 닿는 시점 | 약 4.7년 | 134,217,728 ÷ 28.5 MB |
| 압축 후 크기 | 약 8.8 MB/년 | 추측입니다: GA-f25의 압축 비율(원본 17 MB가 gc 뒤 5.3 MB, 0.31)을 적용했습니다. |
| 학습자 300명의 `learners/` 원본 | 약 8.5 GB/년 | 28.5 MB × 300 |
| 학습자 300명의 기록 저장소 압축 | 약 2.6 GB/년 | 8.8 MB × 300 |
| 권장 10 GB에 닿는 시점 | 약 3.8년 | AP-c23. 10 ÷ 2.6 |

대책 두 가지는 이 계약에 넣지 않았습니다. 오래된 월 파일을 요약한 checkpoint로 바꾸는 방안(M5)과 오래된 학습자 폴더를 보관용 저장소로 옮기는 방안입니다. 별도 결정이 필요합니다.

프로필 R(대안)에서 릴레이가 REST로 학습자 동기화마다 commit을 만든다고 가정합니다.

- 요청 수는 `F + 4`입니다. blob F개, tree 1, commit 1, ref 1, merge 1입니다. F는 바뀐 파일 수입니다.
- 한도는 시간당 500건입니다(AP-m4, VA-C21).
- F=1이면 시간당 100회입니다. F=2이면 약 83회입니다. 계산입니다.
- 학습자 300명이 10분마다 동기화하면 시간당 1,800회가 필요합니다. 계산입니다.
- 추측입니다: blob, tree, commit, ref, merge 요청이 모두 "content-generating"으로 센다는 가정입니다(K6).
- 그래서 기준선은 서버 clone과 배치 push입니다. flush마다 push 1회입니다. flush 간격 60초면 분당 1회이고 권장 한도 6회 안입니다(AP-c23).

프로필 P(확정)의 병합 수입니다.

- 검증기는 PR마다 병합 요청 1건을 씁니다. 한도가 시간당 500건이라고 가정합니다.
- sweep 간격이 15분이면 학습자 한 명이 시간당 최대 4건입니다. 동시에 활성인 학습자 125명까지 안에 듭니다. 계산입니다.
- 간격을 30분으로 늘리면 250명까지입니다. 계산입니다.
- 추측입니다: `GITHUB_TOKEN`의 병합 요청에 같은 한도가 적용됩니다. `GITHUB_TOKEN`은 저장소당 시간당 1,000회 한도도 있습니다(VA-C20). 목록 조회가 이 한도를 얼마나 쓰는지 계산하지 않았습니다. 미검증입니다.

`main` 이력의 증가입니다.

- 학습자 한 명이 하루에 병합 3회를 하면 브랜치 commit 3개와 merge commit 3개가 생깁니다. 연 약 2,190개입니다. 계산입니다. GA-f25의 시뮬레이션도 하루 commit 3개를 가정했습니다.
- 학습자 300명이면 연 약 65.7만 개입니다. 계산입니다.
- 이 이력이 clone과 `git log` 속도에 주는 영향은 모르겠습니다. 미검증입니다(K13). 완화책은 `merge_interval_s`를 늘리는 것입니다.

---

## 12. 스케줄러 소유권과 위임 결정의 반영

### 12.1 결정 9 (사용자 선택 대기)

위임 제안입니다(위임 9). 사용자가 바꿀 수 있습니다.

1. 알고리즘은 학습자가 소유합니다. 교사는 덱별로 알고리즘을 고정하지 못합니다.
2. 교사는 권장 `desired_retention`을 preset에 둘 수 있습니다. 학습자의 `cfg`가 덮어씁니다(V1:615, V1:1689).
3. 신규 학습자의 기본값은 SM-2입니다. FSRS parity 게이트를 통과한 릴리스부터 기본값을 FSRS-6, 목표 유지율 0.9로 바꿉니다.
4. 모든 `rev`에 `sched`(`sm2`, `fsrs6`, `import`)를 기록합니다. 대시보드는 `sched`별로 유지율을 나눕니다(M18).
5. 게이트 통과 전에 FSRS를 켜면 UI가 "Anki와 수치가 다를 수 있음"을 표시합니다.
6. wheel에서 기본 FSRS 파라미터 21개를 읽는 것은 2026-12-17 smoke test로 확인했습니다(`defaults.config.fsrs_params_6`). `dr`과 `dec`는 미검증입니다(13절의 O08).

| 영역 | 영향 | 규칙 |
|---|---|---|
| 이벤트 | `rev`마다 `sched`가 필요합니다. | 6.3절 |
| 접기 | 영향이 없습니다. | 접기는 스케줄러를 모릅니다. `after`만 씁니다. |
| 알고리즘 전환 | 기존 카드의 `after`는 그대로입니다. | `s`와 `d`가 null이면 다음 답변 때 앱이 계산합니다(H16). |
| 유효 설정 | 4단 병합입니다. | 교사 preset, `cfg all`, `cfg p:`, `cfg d:` 순입니다. |
| 파라미터 변경 | 기존 카드를 바꾸지 않습니다. | 전체 재계산은 명시적 `ovr sched resched`입니다(7.7절). |
| 지표 | 코호트를 `sched` 값으로 나눕니다. | `sm2`와 `fsrs6`을 섞어 비교하지 않습니다. |
| 교사 잠금을 채택할 때 | preset JSON에 `locked: [필드 이름]`을 더합니다. | 읽는 쪽이 잠긴 키의 `cfg`를 무시합니다. 줄 형식은 바뀌지 않습니다. |

교사 잠금을 채택해도 검증기는 모릅니다. 덱 저장소를 읽지 않기 때문입니다. 잠긴 키의 `cfg` 줄은 허용되지만 효과가 없습니다. 이는 작은 변경입니다(14.2절).
학습 기록은 자기 보고입니다. 교사가 알고리즘을 고정해도 학습자가 `cfg`로 덮을 수 있어 강제할 수 없습니다(결정 3, 위임 9).

### 12.2 위임 5-12의 반영

| 위임 | 이 계약에서 반영한 곳 | 상태 |
|---|---|---|
| 5. git은 dulwich 단일 경로, git 번들 안 함 | 학습자 앱은 git을 쓰지 않습니다. P(확정)의 학습자 쓰기는 REST입니다(12.3절). R(대안)은 릴레이 업로드입니다(11.4절). dulwich는 교사 게시와 덱 fetch에 씁니다. | P 쓰기 경로는 변경 알림이 필요합니다. |
| 6. OS와 서명 | 계약 범위 밖입니다. Windows 지원은 2026-12-17에 결정했습니다(K10). | 영향 낮음 |
| 7. device flow, 만료 토큰, GitHub.com만 | 11.1절, 11.4절, 11.5절 | 반영 |
| 8. 인력과 일정 | 계약 범위 밖입니다. 18.2절에 spike 목록이 있습니다. | 반영 |
| 9. 스케줄러 | 12.1절 | 사용자 선택 대기 |
| 10. 첫 릴리스 범위 | 학습자 콘텐츠 읽기 전용(3.3절, 11.5절). 복습 기록 가져오기는 P1이며 `i-` 장치와 `sched=import`로 예약했습니다. | 반영 |
| 11. 법적 검토 | 열린 항목입니다. P는 공개 동의 필수, 미성년자 미등록, R(대안)의 relay IP 미기록(10.1절, 11.5절) | 열림 |
| 12. 문자열 catalog, 영어 완성, UI 호스팅 없음, id별 디렉터리 | 9.1절, 10.1절 | 반영 |

위임 10의 import 장치 이름은 `import-<sha8>`이었습니다(V1:618). 이 계약은 경로 정규식을 하나로 맞추려고 `i-` + base32 12자로 바꿨습니다.

### 12.3 위임 5에 대한 변경 알림

위임 5는 P에서 "dulwich로 fork의 장기 브랜치에 push"한다고 적었습니다. 이 계약은 REST Git Data API를 씁니다.

- dulwich push는 fork 전체를 clone해야 합니다. 공개 기록 저장소의 모든 학습자 이력이 내려옵니다.
- 학습자 300명이면 압축 후에도 연 약 2.6 GB입니다(11.7절).
- dulwich의 10k 파일 clone은 git보다 약 4.5배 느립니다(위임 5, V1:1979).
- REST 방식은 자기 장치 파일과 `profile.json`만 씁니다. 로컬에 git 상태가 없습니다.
- 대가는 REST 호출 수입니다. 학습자 토큰의 한도는 시간당 5,000회입니다(VA-C20). 요청은 학습자 한 명당 `F + 3` 안팎입니다. 계산이며 PR 호출은 뺐습니다.
- 이 변경은 위임 5의 일부를 바꿉니다. 프로필 P 확정(2026-12-17, 사용자 지시)으로 적용합니다. git 바이너리는 학습자 앱의 필수 조건이 아닙니다.

---

## 13. oracle wheel 의존과 동결 게이트

Critique 12번은 oracle wheel이 핵심인데 검증되지 않았다고 지적했습니다. 이 계약에서 Anki의 동작에 기대는 값은 모두 oracle로 확인할 때까지 provisional입니다.

### 13.1 현재 사실

- PyPI의 `anki` 26.11 wheel은 oracle로 쓸 수 있습니다. 조건이 붙습니다(OW).
- wheel은 6개 플랫폼용이고 macOS arm64를 포함합니다. `requires_python`은 `>=3.10`입니다(OW).
- 이번 조사는 읽기 전용이었습니다(OW). 그 뒤 2026-12-17에 smoke test 9단계를 직접 실행해 통과했습니다. 설치, aqt 없는 import, 새 collection, 노트 추가, SM-2 답하기, 기본 FSRS params(21개), FSRS 활성화, V18 export와 import 왕복, 결정성입니다. macOS arm64의 Python 3.12.11, 3.13, 3.14.6에서 확인했습니다. `tests/oracle/test_smoke.py`의 oracle 시험 12개도 Python 3.11.6, 3.12, 3.13, 3.14에서 통과했습니다. `ANKI_TEST_MODE=1`이 필수입니다. 없으면 interval fuzz가 켜져 ivl이 70~81로 흩어집니다. 설정하면 75로 고정됩니다. .apkg 안의 `collection.anki2`는 노트 1개짜리 스텁(ver 11)이라 노트 수는 `collection.anki21b`(col.ver 18)로 셉니다. 버튼 라벨은 U+2068, U+2069로 감싸집니다. Linux, Windows, Python 3.15, FSRS 복습 이력이 있는 카드의 간격은 미검증입니다. `left` 인코딩, `reps`와 `lapses` 파생 규칙, `rk`와 `why` 매핑도 smoke test 범위 밖이라 미검증입니다(13.3절).
- 소스 commit d0d3522는 어떤 PyPI release와도 같은 commit이 아닙니다. rslib 동작은 26.11과 같다고 봅니다(OW).
- 이 판단은 파일 목록 비교에 근거합니다. 전체 diff를 직접 읽지 않았습니다(OW risks).

### 13.2 고정 값

| 항목 | 값 | 근거 |
|---|---|---|
| wheel | `anki==26.11` 정확히 pin. 26.12b1과 main은 피합니다. | OW conditions |
| oracle venv | Python 3.13 고정 (대체됨: Python 3.11 유지, 2026-12-17. 3.11 기본, 3.12~3.14에서도 통과) | 위임 5. OW는 3.12 또는 3.13을 권했습니다. |
| 시스템 Python 3.15 | abi3 wheel의 import 호환 미검증 | OW, delegated-decisions.md 12절 |
| 실행 환경 | `ANKI_TEST_MODE=1`. 로컬 02:00-04:00에는 실행을 거부합니다. | OW, V1:815 |
| 격리 | oracle dependency group 전용. `src/`에서 import 금지. 코드 vendoring 금지. | OW conditions, 위임 11 |
| 플랫폼 | ubuntu-22.04 이상, macOS 12 이상, Windows runner. glibc 2.31 이하와 musl은 설치 불가 | OW conditions |
| golden 출력 | 버전을 golden에 기록합니다. golden JSON을 commit해도 되는지는 법적 검토 대상입니다. | OW conditions |
| FSRS 기준 | anki wheel의 출력. py-fsrs는 보조 교차 검증입니다. | OW, 위임 9 |

### 13.3 oracle로 확인할 계약 항목

| ID | 계약 항목 | 계약 절 | 현재 근거 | 확인 방법 | 실패 시 |
|---|---|---|---|---|---|
| O01 | `rk` 0-5의 의미와 `(rk, fac)` 해석(cram, reset) | 6.3 | F5, R12 | `answer_card` 뒤 revlog 행 비교 | `rk` 표를 고치고 `v`를 올립니다. |
| O02 | `fq` 분류와 일일 counter | 6.3, 7.5 | H3, V1 | 무작위 이력에서 deck-tree count와 비교 | counter 규칙을 고칩니다. |
| O03 | `after`의 `left` 인코딩, `fac`, `due` 의미 | 6.4 | 확인(2026-12-17, anki 26.11, macOS arm64, Python 3.11 venv). `pos`는 미검증 | `answer_card` 전후 card 필드 비교 | 필드 설명을 고칩니다. |
| O04 | `reps`와 `lapses` 파생 규칙 | 7.3 | 추측입니다 | 이력 수천 건에서 card 값과 비교 | 규칙을 `after` 저장으로 바꿀지 판단합니다. |
| O05 | bury의 수명, queue -2와 -3 | 7.2, 7.5 | gap 4. 숫자 대응 미검증 | 형제 bury 뒤 rollover 경계 비교 | `bury` 레지스터를 둘로 나눕니다. |
| O06 | revlog `ivl`의 음수 초 표기 | 6.3 | L1 | revlog 행 비교 | 부호 규칙을 고칩니다. |
| O07 | `ovr sched`의 `why`와 revlog kind | 6.5 | 추측입니다 | forget, set due, reposition 뒤 revlog 비교 | 매핑 표를 고칩니다. |
| O08 | 기본 FSRS 파라미터, `dr`, `dec` | 6.4, 6.7 | 기본 params 21개는 smoke test로 확인(2026-12-17). `dr`, `dec`는 미검증 | wheel에서 읽기 | SM-2 기본을 유지합니다. |
| O09 | FSRS 수치 허용 오차 | 8.4 | V1:1035 | Rust f32와 Python f64 비교 | parity 게이트를 닫아 둡니다. |
| O10 | `after` 필드가 카드의 스케줄 상태를 모두 담는지 | 6.4 | R14 | `answer_card` 전후로 바뀐 card 필드 목록 | 필드를 더하고 `v`를 올립니다. |
| O11 | 복습 기록 가져오기(P1)의 `rk`, `ivl` | 6.3 | V1:471 | 가져온 revlog와 비교 | P1에서 정합니다. |
| O12 | cloze ord = N-1, template 식별 | 4.2 | R15 | V18 fixture의 card ord | card_key 규칙을 고칩니다. |

이 표의 "추측입니다" 항목은 초안과 이번 조사에서 근거를 찾지 못했습니다.

### 13.4 smoke test와 동결 게이트

위임 5의 spike S4와 같습니다. S4는 2026-12-17에 통과했습니다. 아래 6단계는 계획 때의 절차이고, 실제 smoke test는 9단계입니다(13.1절). Phase 1 exit check를 `--collect-only`에서 이 smoke test로 바꿉니다.

1. oracle venv(Python 3.13, 대체됨: Python 3.11 유지, 2026-12-17)에 `anki==26.11`을 설치합니다.
2. `ANKI_TEST_MODE=1`로 collection을 만듭니다.
3. 카드 하나에 `answer_card`로 답합니다. 전후의 card 필드와 revlog 행을 JSON으로 저장합니다.
4. V18 apkg를 export합니다.
5. 기본 FSRS params를 읽습니다.
6. 결과로 13.3절의 O01-O12 중 확인한 항목을 표시합니다.

동결 게이트입니다.

| 상태 | 동결 범위 |
|---|---|
| S4 통과 | `format_version` 1을 전부 동결합니다. |
| S4 미통과 | 구조(경로, id, 공통 필드, 정렬 키, undo, 레지스터)만 동결합니다. 6.3절과 6.4절의 Anki 의미 필드는 provisional입니다. |
| provisional 필드의 변경 | 필드 이름 변경 없이 의미 설명만 고치면 작은 변경입니다. 이름이나 타입을 바꾸면 이벤트 `v`를 올립니다. |

- wheel을 쓸 수 없는 플랫폼이면 golden-only로 갑니다. Anki 소스 테스트를 옮겨 만든 golden과 `tests/oracle/KNOWN_DIFFS.md`를 씁니다(V1:837).
- golden-only에서는 provisional 필드를 소스 대조 두 곳이 일치할 때까지 동결하지 않습니다.
- 이 위험은 high입니다. Critique의 제안(위험 등급 상향)을 따릅니다(OW risks).
- 이 문서의 예시 수치는 oracle로 만든 값이 아닙니다.
- 계약 자체는 런타임에 oracle에 의존하지 않습니다. 배포 앱은 wheel을 import하지 않습니다(OW conditions).

---

## 14. 호환과 format_version 올리기 규칙

### 14.1 버전 세 가지

| 버전 | 위치 | 대상 |
|---|---|---|
| 이벤트 `v` | 모든 줄 | 줄 스키마와 접기 의미 |
| 기록 `format_version` | `course.json`, `profile.json` | 폴더 구조, 파일 이름 규칙, `profile.json` 필드 |
| 덱 `format_version` | `sunreeview.toml`, 노트 JSON | 덱 저장소 구조와 노트 JSON |

### 14.2 올리는 규칙

| 변경 | 버전 | 절차 |
|---|---|---|
| 선택 필드 추가 | 안 올립니다 (작은 변경) | 검증기를 먼저 배포합니다. 그 뒤 앱을 냅니다. 옛 앱은 모르는 필드를 무시합니다. |
| 새 `ovr` op, 새 `cfg` 키 추가 | 안 올립니다 (작은 변경) | 같은 순서입니다. 옛 앱은 모르는 op와 키를 건너뛰고 보존합니다. |
| 새 `k` 추가 | 이벤트 `v`를 올립니다 | 접기 의미가 달라질 수 있습니다. |
| 필수 필드 추가, 필드 삭제, 필드 의미 변경 | 이벤트 `v`를 올립니다 | |
| 폴더 구조, 파일 이름, 정렬 키, id 규칙 변경 | 기록 `format_version`을 올립니다 | `sunreeview-admin migrate`(제안)로 운영자가 한 번에 옮깁니다. |
| 노트 JSON, 덱 구조 변경 | 덱 `format_version`을 올립니다 | 덱 저장소 도구가 옮깁니다. |

옛 앱의 동작입니다(M4).

1. 알려진 `v`의 줄에서 모르는 필드는 무시합니다.
2. 알려진 `v`의 줄에서 모르는 `ovr` op, 모르는 `cfg` 키, 모르는 `k`는 건너뜁니다. 개수를 보고합니다. 새 `k`는 `v`를 올리므로 정상 쓰기에서는 모르는 `k`가 나오지 않습니다. 건너뛰는 것은 읽는 쪽의 방어입니다.
3. 모르는 `v`가 있으면 재구축을 멈춥니다. "앱 업데이트 필요"를 보여줍니다. 새 줄을 쓰지 않습니다.
4. 기록 `format_version`이 앱이 아는 값과 다르면 동기화를 멈춥니다. 로컬 학습은 계속합니다.
5. 새 앱은 `course.json`의 `v_max`를 넘는 `v`로 쓰지 않습니다.
6. 한 파일 안에 서로 다른 `v`의 줄이 섞여도 됩니다.

알 수 없는 키를 다루는 방식은 읽는 쪽에 따라 둘입니다. 같은 파서가 `strict` 인자로 둘을 지원합니다.

| 모드 | 읽는 쪽 | 알 수 없는 키 |
|---|---|---|
| 엄격(`strict=True`, 파서의 기본값) | 검증기와 `verify` | 거부합니다(`E_SCHEMA`). V05와 V11이 이 모드입니다. |
| 관대(`strict=False`) | 앱 | 무시하고 버립니다. 알려진 `v`의 줄에서 알 수 없는 `ovr` op, `cfg` 키, `k`는 건너뛰고 개수를 보고합니다. |

- 두 모드에서 같은 것입니다. 필수 키 누락, 타입, 열거값, 정규식, `E_FORMAT` 검사입니다.
- 새 `v`나 새 `format_version`은 관대 모드에서도 `E_FORMAT`입니다.
- 이 구분은 이벤트 줄, `profile.json`, `course.json`, 노트 JSON에 적용합니다.
- `roster.yml`에는 관대 모드가 없습니다. 모르는 키는 항상 오류입니다(5.2절).
- 앱의 읽기 경로는 관대 모드를 명시해서 고릅니다. 검증기 쪽 읽기는 기본값을 씁니다.
- 관대 모드로 읽은 `profile.json`을 앱이 다시 쓰면 알 수 없는 키가 사라집니다.
- 이벤트 줄은 추가만 하므로 원문이 남습니다.

알 수 없는 키는 엄격 모드가 거부하므로(V05) 작은 변경은 반드시 검증기를 먼저 배포합니다.

### 14.3 동결

- 계약은 Phase 1 종료 때 `format_version` 1로 동결합니다. 동결은 버전이 있는 RFC로 합니다(gap 13).
- 동결 범위는 13.4절의 게이트가 정합니다.
- 동결 뒤 바꾸려면 14.2절의 표를 따릅니다. 동결 전에는 0.x 개발 중으로 보고 자유롭게 고칩니다.
- 이 계약의 변경은 이 문서를 먼저 고치고 다른 절을 맞춥니다.

### 14.4 접기 의미를 바꾸는 변경 (예: rebase 도입)

7.6절의 측정에서 동시 답변 빈도가 높으면 동시 답변을 합치는 규칙을 바꿉니다. 절차입니다.

1. 이벤트 `v`를 2로 올립니다.
2. `v` 1 줄은 옛 규칙으로 접습니다. `v` 2 줄은 새 규칙으로 접습니다. 한 파일에 섞여도 됩니다.
3. 새 규칙은 `pe`를 입력으로 쓸 수 있습니다. 이미 쓴 `pe`가 입력 자료입니다.
4. 검증기를 먼저 배포하고 앱을 냅니다.
5. 모든 장치가 같은 접기 결과를 내는지 8.5절의 테스트로 확인합니다.

---

## 15. v1과 위임 구조와의 대응

### 15.1 v1과의 대응

v1은 계획이고 배포된 학습 기록이 없다고 봅니다. 저장소 이력은 skeleton, 계획 문서, 조사 자료, oracle smoke test뿐입니다(commit `b7064ce`부터 `bda6e08`까지). 미검증입니다. 그래서 데이터 마이그레이션은 없습니다. 이름과 위치만 대응합니다.

| v1 | v2 계약 |
|---|---|
| 브랜치 `learner-data` (orphan) | 학습자 장기 브랜치 `learner/<id>` |
| `learner/<learner_id>/log/<device>/<YYYY-MM>.jsonl` | `learners/<id>/events/<장치 id>/<YYYY-MM>[.pN].jsonl` |
| `learner_id` UUIDv4 | 숫자 GitHub id |
| `device_id` UUIDv4 | `d-` + 12자 base32 |
| 이벤트 키 `(device, t_ms)` | `(장치 id, seq)` |
| `t_ms` | `ts` |
| `k:'review'` | `k:"rev"` |
| `kind` 0-5 | `rk` |
| `rating`, `r`(retrievability) | `rating`, `rr` |
| `card` = `<guid>:<template_id>` | `<note_id>-t<template_id>` |
| `after`에 `reps`, `lapses` | 뺍니다. 파생합니다. |
| `after`에 `dr`, `decay`, `lrt`, `pos` 없음 | 선택 필드로 추가(H16) |
| `k:'ovr'`의 `op`, `card`, `value` | `op`, `tgt`, `val` |
| `k:'undo'`의 `target` | `k:"undo"`의 `tgt`(seq) |
| `profile.json`의 `devices`, `tz`, `rollover_hour`, `epoch_date` | `profile.json`은 동의와 등록. `rollover`는 `cfg`. `devices`, `tz`, `epoch_date`는 폐기 |
| `config.json` | `cfg` 이벤트 |
| `notes/<guid[0:2]>/<guid>.json` | `decks/<slug>/notes/<note_id 앞 2자>/<note_id>.json` |
| `merge=union` | 쓰지 않습니다 |
| deck_id, notetype_id, preset_id UUIDv4 | base32 12자(줄 크기를 줄이고 대소문자 문제를 없앱니다) |

### 15.2 위임 결정 1의 폴더 구조 변경 알림

| 위임 구조 | 이 계약 | 이유 |
|---|---|---|
| 운영자 리포에 `decks/<deck-slug>/` | 덱 저장소로 이동 | 3.1절 |
| `events/<device-id>/<YYYY-MM>.jsonl` | `<YYYY-MM>[.pN].jsonl` | 512 KiB 롤오버(R-git-11) |
| `profile.json`: 동의 버전, 동의 시각, login 별칭 | `sync`, `enrolled_decks`, `rev`를 더함 | 탈퇴와 등록(H7, M16) |
| 결정 2의 수집 항목 6개 | 3개 추가: `utc_offset`, `app_version`, `deck_version` | 5.3절 |
| (없음) | `course.json`, `erasure-log/`, `feedback/`(예약) | 5.1절, 10.5절 |
| (없음) | `tools/validate.pyz` | 11.1절 |

사용자에게 이 변경을 알립니다.

---

## 16. 다른 절에 주는 요구

절 번호 S01-S08(두 자리)은 triage의 `owner_section`입니다. spike 번호 S1-S14(한 자리)는 `delegated-decisions.md` 10절의 목록입니다. 둘은 다릅니다.
S05와 S07의 정확한 제목은 이번 조사에서 확인하지 못했습니다.

| 절 | 이 계약이 정하는 것 |
|---|---|
| S01 아키텍처 | `gitsync`는 전송 인터페이스(`get_state`, `append`, `status`)와 두 구현(P, R)으로 나눕니다(P 확정, R은 대안으로 남김). 앱은 기록 저장소를 clone하지 않습니다. 저장소는 둘입니다. orphan 브랜치와 fork 탐색을 지웁니다. 데이터 디렉터리는 id별입니다. |
| S02 스케줄러 | `after` 필드 목록(6.4)을 따릅니다. `reps`와 `lapses`는 이벤트에서 셉니다. `fq`, `did`, `odid`, `bs`, `lk`를 답변 시점에 씁니다. `update_deck_stats`를 부모 전파까지 이식합니다. `rk` 해석은 `(rk, fac)`입니다. re-import 정책과 alias 도구를 정합니다. |
| S03 데이터 매핑 | 이 문서가 본문입니다. 엔티티 표의 경로와 id를 4절과 7절로 바꿉니다. `card-db-schema.md`는 캐시와 집계 스키마로 다시 씁니다(결정 4, H10). |
| S04 지표와 대시보드 | 유효 이벤트만 씁니다. 날짜는 `day`입니다. 코호트는 `sched`로 나눕니다. 상태 6종(10.4)을 표시합니다. 모든 기록에 "자기 보고"를 표시합니다. enrollment는 `profile.json`과 `roster.yml`입니다. `login_alias`를 이스케이프합니다. cram과 reset은 지표에서 뺍니다. |
| S05 oracle와 테스트 | 17절의 테스트를 넣습니다. 13절의 smoke test를 Phase 1 exit check로 씁니다. |
| S07 단계와 공수 | Phase 1에 spike를 둡니다(18.2절 K1-K13과 위임 5-12의 S1-S14). Phase 4 exit에 fault-injection(`kill -9`, 두 장치 push 경합)과 크기 측정을 넣습니다. |
| S08 위험 | P의 공개 범위, 이력 증가, 동시 답변 손실, 릴레이 운영, 삭제 한계, oracle wheel(high)을 올립니다. |
| 동의 화면 | 동의 항목 9개(5.3절)와 문구(10.1절)를 씁니다. 한국어와 영어를 함께 제공합니다. |
| 다이어그램 | 3.4, 8.2, 9.4, 10.2, 10.5, 11.2, 11.4, 11.5의 다이어그램 여덟 쌍을 원본으로 씁니다. |

---

## 17. 테스트 목록

| 번호 | 테스트 | 기대 |
|---|---|---|
| T01 | guid에 base91 알파벳 전체(`/ : < > ? * \| .` 포함)를 넣습니다. | note_id가 `^[a-z2-7]{16}$`이고 경로가 shard 안에 있습니다. |
| T02 | 대소문자만 다른 guid 둘 | 서로 다른 note_id |
| T03 | guid `..`, `/`, 빈 문자열, 255 byte 초과 | 경로 탈출 없음. 빈 guid는 새 guid로 바뀝니다. |
| T04 | 같은 apkg를 두 번 import | 파일 집합이 같습니다. |
| T05 | 해시 함수를 주입해 note_id 충돌을 만듭니다. | `salt`가 올라가 둘이 다른 파일이 됩니다. |
| T06 | 노트를 다른 덱으로 옮깁니다. | note_id와 기록이 그대로입니다. |
| T07 | 두 장치가 같은 카드를 답하고 도착 순서를 바꿉니다. | digest가 같습니다. |
| T08 | `ts` 동률 | 장치 id 순으로 정렬됩니다. |
| T09 | 시계가 느린 장치의 순차 사용 | 나중 답변이 이깁니다(7.4절). |
| T10 | undo와 연속 undo, 같은 대상의 undo 둘 | counter, `bs`, `lk`, `sched`가 복원됩니다. 두 번째 undo는 서버가 거부합니다. |
| T11 | 잘린 줄 | 재구축은 무시하고 writer는 자릅니다. |
| T12 | 월 파일 롤오버(`.p2`) | digest가 같습니다. |
| T13 | 장치 id 복제 | 갈림을 감지하고 새 장치 id로 옮깁니다. |
| T14 | 같은 `(장치, seq)`에 다른 내용 | 둘 다 제외되고 오류가 납니다. |
| T15 | 미래 `ts` (수신 + 11분) | `E_TS` |
| T16 | 기존 줄을 수정한 PR | `E_APPEND` |
| T17 | 다른 학습자 경로를 바꾼 PR | `E_AUTHOR` 또는 `E_PATH` |
| T18 | 심볼릭 링크, 서브모듈, 삭제 | `E_PATH` |
| T19 | 알 수 없는 키, `cfg` 표 밖의 키 | `E_SCHEMA` |
| T20 | 일일 counter | oracle의 deck-tree count와 같습니다(H3, O02). |
| T21 | 형제 bury 다음 날 | 저절로 풀립니다. `ovr bury false`는 둘 다 지웁니다. |
| T22 | 시간대 변경 | 과거 `day` 집계가 바뀌지 않습니다(M8). |
| T23 | 증분 캐시와 전체 재구축 | digest가 같습니다. |
| T24 | 동기화 끄기 뒤 이벤트 | 서버가 `E_SYNC_OFF`로 거부합니다. 봉인한 줄은 다시 올라가지 않습니다. |
| T25 | 한 장치가 끄고 켠 뒤 다른 장치가 동기화 | 다른 장치가 `epoch` 상승을 보고 미전송 줄을 봉인하고 새 장치 id로 시작합니다. |
| T26 | 삭제 순서 | roster, 브랜치, 폴더 순서가 아니면 다음 병합이 폴더를 되살리는지 확인합니다. |
| T27 | 동시 답변 | `forks`에 카드가 기록되고 `reps`는 두 줄을 모두 셉니다. |
| T28 | 동의 전 이벤트 | `E_CONSENT` |
| T29 | `main` force-push 시뮬레이션 | 릴레이가 병합을 멈춥니다. |
| T30 | smoke test(S4) | 13.1절의 smoke test 9단계가 모두 통과합니다. 2026-12-17에 통과했습니다. |

T01의 파이프는 표 안이라 이스케이프했습니다.

---

## 18. 미검증, 위험, 열린 항목

### 18.1 사용자 결정이 필요한 항목

| 항목 | 내용 |
|---|---|
| 확정(2026-12-17, 사용자 지시): 프로필 P | 전송 계층. R은 대안으로 남긴 기록입니다. 11절 |
| 결정 9 | 스케줄러 소유권. 12.1절 |
| 결정 11 | 삭제 기한, 이력 삭제 의무, 미성년자 규칙, golden JSON commit의 적법성 |
| 4부 Q4 | `review_comment`, `evidence`, 교사의 card 단위 suspend. 교사 피드백은 `feedback/<id>/` 같은 운영자 쓰기 경로에 둘 수 있습니다. 첫 릴리스 포함은 정하지 않았습니다(H11, C8, C10, X19). |
| 위임 변경 알림 | 15.2절. `decks/`를 덱 저장소로 옮겼고, 월 파일에 `.pN`을 더했고, 동의 항목 3개를 더했습니다. |
| 위임 5 변경 알림 | P의 학습자 쓰기를 dulwich push에서 REST로 바꿨습니다(12.3절). |

### 18.2 미검증

| 번호 | 항목 | 확인 방법 | 연결 |
|---|---|---|---|
| K1 | PR 병합 API의 `sha` 고정 동작과 `merge-async` | 임시 저장소 시험 | VA-C26, VA-m1 |
| K2 | 공개 repo ruleset의 우회 목록에 `GITHUB_TOKEN`이 들어가는지 | 임시 저장소 시험 | AP-c9 |
| K3 | `schedule` workflow의 실제 지연과 60일 비활성화 | 1주일 관찰 | AP-m2, VA-C27 |
| K4 | GitHub 서버에 남는 접근 불가 객체의 보존 기간 | GitHub 지원에 문의 | 10.6절 |
| K5 | `merge=binary`를 서버 병합이 따르는지 | 임시 저장소 시험 | U4 |
| K6 | 요청 종류별 content-generating 한도 해당 여부 | 임시 계정으로 측정 | AP-m4 |
| K7 | 장치 갈림 회전 절차 | fault-injection 테스트 | F7, GAV |
| K8 | 동시 답변 손실의 빈도 | Phase 4 측정(`pe`) | 7.6절 |
| K9 | 10만 이벤트 접기 성능 | 합성 로그로 측정 | 미검증 주장 9 |
| K10 | Windows의 파일 잠금과 `fsync` | 2026-12-17 결정: Windows 지원. 구현함, 실기는 Windows CI 확인 | U5 |
| K11 | 줄 크기 평균과 압축 비율 | 실제 학습 기록 측정 | 11.7절 |
| K12 | 비공개 덱 archive의 크기 한도와 시간 | 큰 덱으로 시험 | 위임 5의 S2 |
| K13 | `main` 이력 증가가 clone 속도에 주는 영향 | 합성 이력으로 측정 | 11.7절 |
| S4 | oracle smoke test: macOS arm64, Python 3.12.11, 3.13, 3.14.6에서 통과(2026-12-17). Linux, Windows, Python 3.15, FSRS 복습 이력 카드의 간격은 미검증 | 13.4절 | OW |
| S7 | (R 대안, 폐기) GitHub App 사용자 토큰으로 `GET /user`가 저장소 권한 없이 동작 | 임시 계정 | 위임 7 |
| S8 | OAuth App `public_repo`로 fork 생성과 PR 생성 (P) | 임시 계정 | 위임 7 |
| S12 | 교사 게시용 임시 askpass로 토큰이 Keychain에 남지 않는지 (P) | 로컬 시험 | 위임 7 |
| S10 | (R 대안, 폐기) 토큰이 이 앱의 것인지 확인하는 endpoint | 임시 계정 | AP-m5 |
| S11 | (R 대안, 폐기) 설치 토큰으로 learner 브랜치에 commit하고 main에 병합. 동시 학습자 수에 따른 secondary rate limit | Phase 1 spike | 위임 7, 8 |
| S14 | (R 대안, 폐기) 릴레이 호스트의 접근 로그에서 IP 제외 | 호스트 확인 | 위임 11, 12 |
| 추가 | 병합된 PR의 같은 브랜치에서 새 PR (P) | 임시 저장소 시험 | VA-C35 |
| 추가 | 숫자 계정 id의 불변성과 재사용 | GitHub 문서 확인 | VA-C34 |

### 18.3 이 계약의 약점

1. 동시 답변에서 이른 줄의 `s`와 `d`가 사라집니다(7.6절). 빈도를 `pe`로 잽니다.
2. 동시 오프라인 사용에서 느린 시계가 만드는 순서 오류를 검출하지 못합니다(6.2절).
3. 오프라인에서 끈 동기화는 "알 수 없음"으로 보입니다(10.3절).
4. 끄고 켜면 다른 장치의 미전송 줄도 봉인됩니다. 그 장치의 스케줄이 낡습니다(10.3절).
5. 프로필 P(확정)는 학습 기록을 공개합니다. 삭제해도 이력에서 지울 수 없습니다(10.6절). 결정 2.6이 성립하지 않습니다(11.5절).
6. 기록 저장소는 학습자 수와 연수에 비례해 커집니다. 약 4년에 권장 한도에 닿습니다(11.7절).
7. 교사 두 명이 같은 노트 필드를 고치면 충돌합니다. 도구는 충돌을 찾을 뿐 풀어주지 않습니다(4.3절).
8. 서버는 봉인 규칙을 어기는 앱을 막지 못합니다. 자기 보고 모델의 한계입니다(10.3절).
9. 줄 크기, 한도, 간격 수치는 대부분 추측입니다. 실측 뒤에 `course.json`에서 바꿉니다.
10. Anki 동작에 기대는 필드는 oracle 확인 전까지 provisional입니다(13절).

---

## 19. 해소한 Critique와 triage 항목

| 항목 | 처리한 곳 |
|---|---|
| H1, F6, R2, R-prior-6 (경로와 card_key) | 4.2, 4.3 |
| H2, X5, 모순 5 (상태 모순) | 7.1-7.3 |
| H3 (일일 counter) | 6.3(`fq`, `did`, `odid`), 7.5 |
| H4 (bury) | 6.3(`bs`), 6.5(`bury`), 7.5 |
| H6, X11, R-fork-1 (D1 공개 범위) | 3.1, 11.5, 11.6 |
| H7, R-prior-2 (동의, 탈퇴, 삭제) | 10절 |
| H8, C7, M16 (학습자 식별, enrollment) | 4.2, 5.2, 5.3, 11.2 |
| H9, R6, R11, X7 (id 안정성) | 4.2-4.4, 7.8. 재import 정책은 S02에 넘깁니다. |
| H10 (card-db-schema.md) | 8.3, 16 |
| H11, C8, X19 (교사 피드백) | 열린 항목. `feedback/` 예약(4.1) |
| H16 (FSRS 충실도) | 6.4, 7.7, 12.1 |
| C2, C5, C11 | 4.2, 7.2, 5.2 |
| M1 (undo) | 6.6, 7.3 |
| M2 (결정적 재구축) | 8.3 |
| M3, R-git-15, F7 (writer, 장치 중복) | 6.10, 9.6 |
| M4, U4 (`.gitattributes`, 형식 협상) | 4.5, 14.2 |
| M5, R-git-11 (크기, 롤오버) | 6.9, 11.7 |
| M6, X21 (콘텐츠 병합 주장) | 4.3 |
| M7, F4, R4, X9, R-git-10 (이벤트 키) | 6.2 |
| M8 (날짜와 시간대) | 6.3(`day`, `off`), 7.5 |
| M9, C12 (미디어 이름) | 4.2 |
| M18, C6, R13 (스케줄러 소유권) | 12.1 |
| X4 (병합 규칙 분리) | 7.1, 7.2, 6.5(`extend`) |
| X10 (profile과 config 단일 writer) | 5.3, 6.7 |
| F3, U4 (union 안전망) | 9.7 |
| F5, R-prior-5 (`kind`의 `(type, factor)`) | 6.3 |
| F12, R-fork-4, 5, 6 (교사 읽기 경로) | 3.3, 10.4 |
| R-git-9 (commit 신원) | 11.1 |
| R-prior-4 (디렉터리 한도) | 4.3 |
| R-fork-9 (자기 보고) | 10.4, 11.2 |
| U13 (id 충돌 단정) | 4.2. 카드 키의 근거는 충돌이 아니라 cloze와 template의 독립성입니다. |
| U3 (GitHub 동작 미확인) | 11절과 18.2의 K1-K6 |
| Critique 12 (oracle wheel) | 13절 |
| 모순 4, 10 | 7.1, 6.7 |
| 접근 경로 조사 결론 (무료 비공개 리포, 병합된 PR) | 11.1, 11.4, 11.5 |

해소하지 못한 항목은 18.1절과 18.2절에 있습니다.
