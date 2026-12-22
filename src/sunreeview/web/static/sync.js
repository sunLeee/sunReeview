/* Sync, consent and login screen. No build step; every string goes in with textContent. */
"use strict";

(function () {
  /* ---------- strings ---------- */

  var MSG = {
    ko: {
      "skip": "본문으로 건너뛰기",
      "nav.decks": "덱 목록",
      "title": "동기화",
      "lead": "학습 기록을 운영자에게 보내는 기능입니다. 끄고 있어도 학습은 이 컴퓨터에서 계속됩니다.",
      "loading": "불러오는 중...",
      "common.cancel": "취소",
      "common.close": "닫기",
      "common.retry": "다시 시도",
      "state.logged_out": "로컬만 사용 중입니다 (아무것도 보내지 않음)",
      "state.relogin_required": "다시 로그인해야 합니다",
      "state.needs_consent": "동의가 필요합니다",
      "state.consent_outdated": "동의를 다시 받아야 합니다",
      "state.sync_off": "동기화가 꺼져 있습니다",
      "state.sync_on": "동기화가 켜져 있습니다",
      "state.erasure_requested": "삭제를 요청했습니다",
      "state.erased": "삭제가 끝났습니다",
      "state.offline": "오프라인입니다",
      "row.account": "계정",
      "row.consent": "동의 버전",
      "row.last": "마지막 동기화",
      "row.pending": "보낼 줄",
      "row.sealed": "보내지 않기로 한 줄",
      "row.none": "없음",
      "row.never": "아직 없음",
      "row.lines": "{n}줄",
      "time.ago.s": "방금 전",
      "time.ago.m": "{n}분 전",
      "time.ago.h": "{n}시간 전",
      "time.ago.d": "{n}일 전",
      "login.title": "GitHub로 로그인",
      "login.course": "이 앱은 선생님 과정({repo})에 연결되어 있습니다.",
      "login.intro": "GitHub 로그인은 누구인지 확인하고, 동기화를 켰을 때 내 fork에 기록을 올리는 데 씁니다. 필요한 권한은 로그인 뒤 다음 화면에서 자세히 알려 드립니다.",
      "login.expiredBanner": "로그인이 만료됐습니다. 기록은 이 컴퓨터에 그대로 있습니다.",
      "login.button": "GitHub로 로그인",
      "login.starting": "코드를 받는 중...",
      "login.step1": "1. 아래 주소를 엽니다.",
      "login.step2": "2. 이 코드를 입력합니다.",
      "login.step3": "3. 승인하면 이 화면이 저절로 바뀝니다.",
      "login.address": "주소",
      "login.code": "확인 코드",
      "login.open": "주소 열기",
      "login.copyCode": "코드 복사",
      "login.copyAddress": "주소 복사",
      "login.copied": "복사했습니다",
      "login.copyFailed": "복사하지 못했습니다. 코드를 직접 선택해 주세요.",
      "login.waiting": "승인을 기다리는 중입니다...",
      "login.remaining": "남은 시간 {time}",
      "login.cancel": "로그인 취소",
      "login.expired": "코드가 만료됐습니다. 새 코드를 받아 주세요.",
      "login.denied": "로그인을 거부했습니다. 다시 하려면 새 코드를 받아 주세요.",
      "login.error": "로그인 확인에 실패했습니다.",
      "login.newCode": "새 코드 받기",
      "consent.title": "수집 항목에 동의",
      "consent.public.title": "학습 기록은 인터넷에 공개됩니다",
      "consent.public.l1": "인터넷의 누구나 읽을 수 있습니다. 다른 학습자도 읽습니다.",
      "consent.public.l2": "공개 저장소의 git 이력에 영구히 남습니다. 삭제를 요청해도 이력에서 지울 수 없습니다.",
      "consent.public.l3": "GitHub 숫자 id와 로그인 이름이 함께 공개됩니다. 가명이 아닙니다.",
      "consent.public.l4": "로그인 권한 public_repo는 내 모든 공개 저장소에 쓰기를 줍니다.",
      "consent.public.l5": "동의하지 않아도 로그인 없이 이 컴퓨터에서 학습할 수 있습니다.",
      "consent.intro": "동기화를 켜면 아래 9개 항목만 공개 기록 저장소로 보냅니다. 하나씩 읽고 확인해 주세요.",
      "consent.outdated": "수집 항목이 바뀌었습니다. 새 동의가 있을 때까지 보내지 않습니다. 학습은 계속할 수 있습니다.",
      "consent.version": "동의 문구 버전 {v}",
      "consent.who.title": "누가 보는가",
      "consent.who.body": "인터넷의 누구나 봅니다. 운영자도 봅니다. 공개 저장소이므로 비공개가 아닙니다.",
      "consent.never.title": "수집하지 않는 것",
      "consent.never.body": "카드 본문 수정, 자유 입력 글, 장치 이름, 위치, IP 주소는 보내지 않습니다.",
      "consent.items": "수집 항목 9개",
      "consent.confirm": "읽었습니다",
      "consent.sample.title": "실제 한 줄 샘플",
      "consent.sample.body": "기록은 이런 한 줄이 하나씩 쌓입니다. 카드 본문과 입력한 글은 들어 있지 않습니다.",
      "consent.preview.title": "전송 직전 바이트 미리보기",
      "consent.preview.body": "다음에 보낼 내용을 그대로 보여 줍니다. {n}바이트입니다.",
      "consent.preview.none": "지금은 보낼 기록이 없습니다. 첫 전송은 위 샘플과 같은 형식입니다.",
      "consent.count": "{n}/9개 확인함",
      "consent.accept": "동의하고 동기화 켜기",
      "consent.decline": "동의하지 않고 오프라인만 쓰기",
      "consent.accepted": "동의를 저장했습니다.",
      "consent.declined.title": "오프라인으로 학습합니다",
      "consent.declined.body": "동의하지 않았으므로 아무것도 보내지 않습니다. 학습 기록은 이 컴퓨터에만 있습니다.",
      "consent.declined.again": "동의 화면 다시 보기",
      "item.card_id": "카드 ID",
      "item.card_id.d": "어떤 카드인지 구분하는 번호입니다. 카드 내용은 보내지 않습니다.",
      "item.rating": "복습 평가",
      "item.rating.d": "다시, 어려움, 좋음, 쉬움 중 고른 값입니다.",
      "item.timestamp": "시각",
      "item.timestamp.d": "복습한 시각과 날짜입니다.",
      "item.duration": "소요 시간",
      "item.duration.d": "답을 고르기까지 걸린 시간입니다.",
      "item.sched_state": "스케줄러 상태",
      "item.sched_state.d": "다음 복습 시기와 간격 같은 카드의 학습 상태입니다.",
      "item.device_id": "장치 ID",
      "item.device_id.d": "장치를 구분하는 임의의 코드입니다. 장치 이름은 보내지 않습니다.",
      "item.utc_offset": "UTC 시차",
      "item.utc_offset.d": "하루의 경계를 맞추기 위한 시차 값입니다. 위치는 보내지 않습니다.",
      "item.app_version": "앱 버전",
      "item.app_version.d": "기록 형식을 맞추기 위한 앱 버전입니다.",
      "item.deck_version": "덱 버전",
      "item.deck_version.d": "복습한 시점의 덱 버전입니다.",
      "ctl.title": "동기화 설정",
      "ctl.switch": "동기화",
      "ctl.on": "켜져 있습니다. 새 기록을 보냅니다.",
      "ctl.off": "꺼져 있습니다. 끈 동안의 기록은 영구히 보내지 않습니다.",
      "ctl.turnOn": "동기화 켜기",
      "ctl.turnOff": "동기화 끄기",
      "ctl.now": "지금 동기화",
      "ctl.nowBusy": "동기화하는 중...",
      "ctl.nowOff": "동기화를 켜면 보낼 수 있습니다.",
      "ctl.offNote": "다시 켜면 새 장치 ID로 시작합니다.",
      "result.title": "마지막 결과",
      "result.sent": "{n}줄을 보냈습니다.",
      "result.none": "보낼 새 기록이 없습니다.",
      "result.files": "파일 {n}개",
      "result.bytes": "{n}바이트",
      "result.merged.done": "병합 완료",
      "result.merged.queued": "병합 대기열에 있습니다",
      "result.merged.pending": "운영자 승인을 기다립니다",
      "warn.public": "공개 경고: 보낸 기록은 공개 저장소의 git 이력에 영구히 남고 누구나 읽을 수 있습니다.",
      "when.title": "언제 보내나요",
      "when.body": "앱을 열 때 한 번, 앱을 닫을 때 한 번, '지금 동기화'를 누를 때 보냅니다. 로그인하고 동의하기 전에는 아무것도 보내지 않습니다.",
      "periodic.label": "주기적으로도 보내기",
      "periodic.off": "끔 (기본)",
      "periodic.n": "{n}분마다",
      "periodic.note": "기본은 꺼짐입니다. 가장 짧게 {n}분까지 고를 수 있습니다.",
      "history.title": "지금까지의 기록",
      "history.all": "지금까지의 기록도 보내기 (기본)",
      "history.allNote": "이 컴퓨터에 쌓인 기록 {n}줄이 첫 전송에 함께 올라갑니다.",
      "history.fromNow": "지금부터만 보내기",
      "history.fromNowNote": "지금까지의 기록 {n}줄은 보내지 않고 봉인합니다. 봉인한 줄은 나중에도 보내지 않습니다.",
      "row.syncing": "동기화하는 중...",
      "review.title": "운영자 검토",
      "review.none": "열린 PR이 없습니다.",
      "review.open": "PR #{n} 검토를 기다립니다",
      "review.link": "PR #{n} 열기",
      "review.pending": "승인 대기 (pending-approval): 운영자가 명단에 올리면 병합됩니다.",
      "merge.delay": "검증과 병합은 GitHub 사정으로 40분 이상 걸릴 수 있습니다. 운영자가 즉시 실행하면 더 빠릅니다.",
      "review.rejected": "거절됨 (rejected): 아래 코드를 고친 뒤 다시 보냅니다.",
      "review.merged": "병합됨: {n}번",
      "review.codes": "거절 코드",
      "code.E_PATH": "허용되지 않은 경로에 기록이 있습니다.",
      "code.E_AUTHOR": "기록을 보낸 계정이 학습자 폴더의 주인과 다릅니다.",
      "code.E_SCHEMA": "기록 줄의 형식이 맞지 않습니다.",
      "code.E_SEQ": "줄 번호가 끊기거나 겹칩니다.",
      "code.E_TS": "줄의 시각이 맞지 않습니다.",
      "code.E_SIZE": "한 번에 보낸 양이 한도를 넘었습니다.",
      "code.E_APPEND": "이미 올라간 기록이 바뀌었습니다. 기록은 뒤에 덧붙이기만 됩니다.",
      "code.E_CONSENT": "동의 문구가 낡았습니다. 새 동의가 필요합니다.",
      "code.E_SYNC_OFF": "동기화를 끈 상태의 기록입니다.",
      "code.E_FORMAT": "앱과 서버의 기록 형식이 다릅니다. 앱을 업데이트해 주세요.",
      "code.E_ROSTER": "운영자가 아직 명단에 올리지 않았습니다.",
      "code.E_ERASED": "삭제된 계정입니다.",
      "code.E_STALE": "서버 상태가 바뀌었습니다. 곧 다시 시도합니다.",
      "code.E_BUSY": "서버가 바쁩니다. 곧 다시 시도합니다.",
      "code.E_AUTH": "로그인 정보가 맞지 않습니다.",
      "code.E_ENROLL_CODE": "가입 코드가 없거나 맞지 않습니다. 선생님께 코드를 확인해 주세요.",
      "code.E_ENROLL_CLOSED": "지금은 새 학습자를 받지 않습니다. 선생님께 문의해 주세요.",
      "join.title": "가입 코드",
      "join.body": "선생님이 알려 준 가입 코드를 한 번 입력합니다. 코드는 저장하지 않고 서명만 이 컴퓨터에 남깁니다.",
      "join.label": "가입 코드",
      "join.save": "코드 확인",
      "join.saving": "확인하는 중...",
      "join.empty": "가입 코드를 입력해 주세요.",
      "join.done": "가입 코드를 확인했습니다. 다음 동기화 때 보냅니다.",
      "join.have": "가입 코드를 이미 입력했습니다. 바꾸려면 다시 입력합니다.",
      "code.unknown": "알 수 없는 코드입니다.",
      "off.title": "동기화를 끌까요?",
      "off.warn": "끈 동안의 기록은 영구히 보내지 않습니다.",
      "off.unsent": "아직 보내지 않은 줄이 {n}개 있습니다.",
      "off.unsent0": "아직 보내지 않은 줄은 없습니다.",
      "off.keepLocal": "기록은 이 컴퓨터에 계속 남고 학습도 그대로 됩니다.",
      "off.cancel": "취소",
      "off.sendThenOff": "지금 보내고 끄기",
      "off.off": "보내지 않고 끄기",
      "erase.title": "내 데이터 삭제",
      "erase.body": "운영자에게 내 기록의 삭제를 요청합니다. 운영자가 확인한 뒤 처리하므로 바로 지워지지 않습니다. 이미 공개된 이력과 다른 사람의 복사본에서는 지울 수 없습니다.",
      "erase.limit": "삭제한 뒤에도 운영자의 백업과 git 이력에는 남을 수 있습니다.",
      "erase.button": "삭제 요청...",
      "erase.step1": "삭제를 요청할까요?",
      "erase.step1b": "요청하면 동기화가 꺼지고 더 이상 보내지 않습니다. 이 컴퓨터의 학습 기록은 그대로입니다.",
      "erase.next": "계속",
      "erase.step2": "마지막 확인",
      "erase.check": "삭제 요청을 보내면 되돌릴 수 없고, 같은 계정으로 다시 가입하려면 운영자의 승인이 필요하다는 것을 이해했습니다.",
      "erase.send": "삭제 요청 보내기",
      "erase.sent": "삭제를 요청했습니다.",
      "erase.requested": "운영자가 요청자를 확인한 뒤 삭제합니다. 끝나면 이 화면이 바뀝니다. 그동안 동기화는 꺼져 있습니다.",
      "erase.done": "운영자가 기록 폴더를 삭제했습니다. 이력에 남는 부분은 운영자가 따로 알립니다. 다시 가입하려면 로그인하고 새로 동의해야 합니다.",
      "logout.title": "로그아웃",
      "logout.body": "이 컴퓨터에서 로그인 정보를 지웁니다. 학습 기록은 그대로입니다.",
      "logout.button": "로그아웃",
      "logout.done": "로그아웃했습니다.",
      "err.title": "문제가 있습니다",
      "err.E_OFFLINE": "인터넷에 연결되지 않았습니다. 기록은 이 컴퓨터에 남아 있고 연결되면 다시 보냅니다.",
      "err.E_AUTH": "로그인이 필요하거나 만료됐습니다. 다시 로그인해 주세요.",
      "err.E_SYNC_OFF": "동기화가 꺼져 있습니다. 보내려면 스위치를 켜 주세요.",
      "err.E_CONSENT": "동의가 필요합니다. 수집 항목 9개를 모두 확인해 동의해 주세요.",
      "err.E_ROSTER": "운영자가 아직 승인하지 않았거나 참가가 중지됐습니다.",
      "err.E_ERASED": "삭제된 계정입니다. 다시 가입하려면 운영자에게 문의해 주세요.",
      "err.E_STALE": "서버 상태가 바뀌었습니다. 잠시 뒤 다시 시도해 주세요.",
      "err.E_BUSY": "서버가 바쁩니다. 잠시 뒤 다시 시도해 주세요.",
      "err.E_FORMAT": "앱이 서버와 기록 형식이 맞지 않습니다. 앱을 업데이트해 주세요.",
      "err.reject": "서버가 기록을 받지 않았습니다.",
      "err.rejectAt": "{path}의 {line}번째 줄: {detail}",
      "err.sync_unavailable": "이 앱은 로컬만 사용합니다. 동기화가 설정되지 않아 아무것도 보내지 않습니다.",
      "local.title": "이 앱은 로컬로만 동작합니다",
      "local.body": "학습 기록은 모두 이 컴퓨터에 남고, 밖으로 아무것도 보내지 않습니다. 학습은 그대로 쓰실 수 있습니다.",
      "local.how": "동기화를 켜려면 설정의 '코스 연결'에 선생님이 알려 준 저장소 이름을 입력하세요. 저장하면 이 화면에서 로그인할 수 있습니다.",
      "local.open": "설정 열기",
      "local.back": "덱 목록으로",
      "local.details": "기술 정보",
      "err.network": "앱에 연결할 수 없습니다. 앱이 실행 중인지 확인해 주세요.",
      "err.generic": "문제가 생겼습니다. 다시 시도해 주세요.",
      "err.code": "오류 코드 {code}",
      "demo.title": "데모 시뮬레이션",
      "demo.body": "이 화면은 메모리에서만 도는 데모입니다. 아래 버튼으로 오류 상태를 만들어 볼 수 있습니다.",
      "demo.offline": "오프라인",
      "demo.relogin": "재로그인 필요",
      "demo.reject": "서버 거절",
      "demo.server_sync_off": "서버 E_SYNC_OFF",
      "demo.more_lines": "기록 25줄 추가",
      "demo.login_denied": "다음 로그인 거부",
      "demo.login_expired": "다음 로그인 만료",
      "demo.erase_done": "삭제 완료로 만들기",
      "demo.pr_open": "PR 검토 대기",
      "demo.pr_pending_approval": "PR 승인 대기",
      "demo.pr_rejected": "PR 거절됨",
      "demo.pr_merged": "PR 병합됨",
      "demo.reset": "정상으로 되돌리기"
    },
    en: {
      "skip": "Skip to content",
      "nav.decks": "Decks",
      "title": "Sync",
      "lead": "This sends your study records to the operator. Study keeps working on this computer while it is off.",
      "loading": "Loading...",
      "common.cancel": "Cancel",
      "common.close": "Close",
      "common.retry": "Try again",
      "state.logged_out": "Local only (nothing is sent)",
      "state.relogin_required": "Please log in again",
      "state.needs_consent": "Consent needed",
      "state.consent_outdated": "New consent needed",
      "state.sync_off": "Sync is off",
      "state.sync_on": "Sync is on",
      "state.erasure_requested": "Erasure requested",
      "state.erased": "Erasure finished",
      "state.offline": "Offline",
      "row.account": "Account",
      "row.consent": "Consent version",
      "row.last": "Last sync",
      "row.pending": "Lines to send",
      "row.sealed": "Lines set aside",
      "row.none": "None",
      "row.never": "Not yet",
      "row.lines": "{n} lines",
      "time.ago.s": "just now",
      "time.ago.m": "{n} min ago",
      "time.ago.h": "{n} h ago",
      "time.ago.d": "{n} d ago",
      "login.title": "Log in with GitHub",
      "login.course": "This app is connected to your teacher's course ({repo}).",
      "login.intro": "GitHub login proves who you are and, once sync is on, lets this app push your records to your own fork. The permission it needs is explained in detail on the next screen after you log in.",
      "login.expiredBanner": "Your login has expired. Your records are still on this computer.",
      "login.button": "Log in with GitHub",
      "login.starting": "Getting a code...",
      "login.step1": "1. Open the address below.",
      "login.step2": "2. Enter this code.",
      "login.step3": "3. Once you approve, this page changes by itself.",
      "login.address": "Address",
      "login.code": "Confirmation code",
      "login.open": "Open address",
      "login.copyCode": "Copy code",
      "login.copyAddress": "Copy address",
      "login.copied": "Copied",
      "login.copyFailed": "Could not copy. Select the code by hand.",
      "login.waiting": "Waiting for approval...",
      "login.remaining": "{time} left",
      "login.cancel": "Cancel login",
      "login.expired": "The code has expired. Get a new code.",
      "login.denied": "The login was denied. Get a new code to try again.",
      "login.error": "Could not check the login.",
      "login.newCode": "Get a new code",
      "consent.title": "Consent to the collected items",
      "consent.public.title": "Your study records are public on the internet",
      "consent.public.l1": "Anyone on the internet can read them. Other learners can read them too.",
      "consent.public.l2": "They stay in the git history of a public repository for good. Even if you ask for deletion, history cannot be erased.",
      "consent.public.l3": "Your GitHub numeric id and login name are shown with them. They are not a pseudonym.",
      "consent.public.l4": "The public_repo permission lets this app write to all your public repositories.",
      "consent.public.l5": "If you do not consent, you can still study on this computer without logging in.",
      "consent.intro": "When sync is on, only the nine items below go to the public records repository. Read each one and confirm it.",
      "consent.outdated": "The collected items changed. Nothing is sent until you consent again. You can keep studying.",
      "consent.version": "Consent text version {v}",
      "consent.who.title": "Who can see it",
      "consent.who.body": "Anyone on the internet, and the operator. The repository is public, not private.",
      "consent.never.title": "What is not collected",
      "consent.never.body": "Edits to card text, free text you type, device names, location and IP addresses are never sent.",
      "consent.items": "Nine collected items",
      "consent.confirm": "I have read it",
      "consent.sample.title": "A real sample line",
      "consent.sample.body": "Your records are lines like this one. They hold no card text and nothing you typed.",
      "consent.preview.title": "Bytes about to be sent",
      "consent.preview.body": "This is exactly what goes out next: {n} bytes.",
      "consent.preview.none": "There is nothing to send right now. The first upload has the format of the sample above.",
      "consent.count": "{n}/9 confirmed",
      "consent.accept": "Consent and turn sync on",
      "consent.decline": "Do not consent, stay offline",
      "consent.accepted": "Your consent is saved.",
      "consent.declined.title": "You study offline",
      "consent.declined.body": "You did not consent, so nothing is sent. Your records stay on this computer.",
      "consent.declined.again": "Show the consent page again",
      "item.card_id": "Card ID",
      "item.card_id.d": "A number that tells cards apart. The card content is not sent.",
      "item.rating": "Review rating",
      "item.rating.d": "The choice you made: Again, Hard, Good or Easy.",
      "item.timestamp": "Time",
      "item.timestamp.d": "When you reviewed, with the date.",
      "item.duration": "Time taken",
      "item.duration.d": "How long you took to answer.",
      "item.sched_state": "Scheduler state",
      "item.sched_state.d": "The learning state of the card, such as the next due time and interval.",
      "item.device_id": "Device ID",
      "item.device_id.d": "A random code that tells devices apart. No device name is sent.",
      "item.utc_offset": "UTC offset",
      "item.utc_offset.d": "A time difference that places the day boundary. No location is sent.",
      "item.app_version": "App version",
      "item.app_version.d": "The app version, so the record format matches.",
      "item.deck_version": "Deck version",
      "item.deck_version.d": "The version of the deck when you reviewed.",
      "ctl.title": "Sync settings",
      "ctl.switch": "Sync",
      "ctl.on": "On. New records are sent.",
      "ctl.off": "Off. Records made while it is off are never sent.",
      "ctl.turnOn": "Turn sync on",
      "ctl.turnOff": "Turn sync off",
      "ctl.now": "Sync now",
      "ctl.nowBusy": "Syncing...",
      "ctl.nowOff": "Turn sync on to send records.",
      "ctl.offNote": "Turning it on again starts a new device ID.",
      "result.title": "Last result",
      "result.sent": "{n} lines sent.",
      "result.none": "There were no new records to send.",
      "result.files": "{n} files",
      "result.bytes": "{n} bytes",
      "result.merged.done": "Merged",
      "result.merged.queued": "Waiting in the merge queue",
      "result.merged.pending": "Waiting for the operator to approve you",
      "warn.public": "Public warning: records you send stay forever in the git history of a public repository. Anyone can read them.",
      "when.title": "When it sends",
      "when.body": "Once when the app opens, once when it closes, and when you press Sync now. Nothing is sent before you log in and consent.",
      "periodic.label": "Also send on a timer",
      "periodic.off": "Off (default)",
      "periodic.n": "Every {n} minutes",
      "periodic.note": "Off by default. The shortest choice is {n} minutes.",
      "history.title": "Records so far",
      "history.all": "Also send the records so far (default)",
      "history.allNote": "The {n} lines on this computer go up with the first send.",
      "history.fromNow": "Send only from now on",
      "history.fromNowNote": "The {n} lines so far are sealed and never sent, now or later.",
      "row.syncing": "Syncing...",
      "review.title": "Operator review",
      "review.none": "No pull request is open.",
      "review.open": "PR #{n} is waiting for review",
      "review.link": "Open PR #{n}",
      "review.pending": "Pending approval: it is merged once the operator lists you.",
      "merge.delay": "Validation and merging can take 40 minutes or more because of GitHub. It is faster when the operator runs it right away.",
      "review.rejected": "Rejected: fix the codes below, then send again.",
      "review.merged": "Merged: {n} times",
      "review.codes": "Rejection codes",
      "code.E_PATH": "A record sits in a path that is not allowed.",
      "code.E_AUTHOR": "The sending account is not the owner of the learner folder.",
      "code.E_SCHEMA": "A record line has the wrong format.",
      "code.E_SEQ": "Line numbers have a gap or repeat.",
      "code.E_TS": "The time of a line is wrong.",
      "code.E_SIZE": "One send was bigger than the limit.",
      "code.E_APPEND": "Records that were already uploaded changed. Records may only be appended.",
      "code.E_CONSENT": "The consent text is out of date. A new consent is needed.",
      "code.E_SYNC_OFF": "These records were made while sync was off.",
      "code.E_FORMAT": "The app and the server disagree on the record format. Update the app.",
      "code.E_ROSTER": "The operator has not listed you yet.",
      "code.E_ERASED": "This account was erased.",
      "code.E_STALE": "The server state changed. The app tries again soon.",
      "code.E_BUSY": "The server is busy. The app tries again soon.",
      "code.E_AUTH": "The login does not match.",
      "code.E_ENROLL_CODE": "The join code is missing or wrong. Ask your teacher for the code.",
      "code.E_ENROLL_CLOSED": "New learners are not accepted now. Ask your teacher.",
      "join.title": "Join code",
      "join.body": "Enter the join code from your teacher once. The code is not kept. Only a signature stays on this computer.",
      "join.label": "Join code",
      "join.save": "Check code",
      "join.saving": "Checking...",
      "join.empty": "Enter the join code.",
      "join.done": "The join code is saved. It is sent with the next sync.",
      "join.have": "A join code is already entered. Enter it again to change it.",
      "code.unknown": "Unknown code.",
      "off.title": "Turn sync off?",
      "off.warn": "Records made while sync is off are never sent.",
      "off.unsent": "{n} lines are not sent yet.",
      "off.unsent0": "There are no unsent lines.",
      "off.keepLocal": "Records stay on this computer and studying works as before.",
      "off.cancel": "Cancel",
      "off.sendThenOff": "Send now, then turn off",
      "off.off": "Turn off without sending",
      "erase.title": "Delete my data",
      "erase.body": "This asks the operator to delete your records. The operator checks and then does it, so it is not instant. History that is already public, and copies others made, cannot be erased.",
      "erase.limit": "Copies may remain in the operator's backups and git history.",
      "erase.button": "Request erasure...",
      "erase.step1": "Request erasure?",
      "erase.step1b": "Sync turns off and nothing more is sent. Your study records on this computer stay.",
      "erase.next": "Continue",
      "erase.step2": "Last check",
      "erase.check": "I understand that this cannot be undone and that joining again with this account needs the operator's approval.",
      "erase.send": "Send erasure request",
      "erase.sent": "Erasure requested.",
      "erase.requested": "The operator checks who asked and then deletes. This page changes when it is done. Sync stays off until then.",
      "erase.done": "The operator deleted your record folder. The operator will say separately what remains in history. To join again, log in and consent anew.",
      "logout.title": "Log out",
      "logout.body": "This removes the login from this computer. Your study records stay.",
      "logout.button": "Log out",
      "logout.done": "Logged out.",
      "err.title": "Something is wrong",
      "err.E_OFFLINE": "There is no internet connection. Records stay on this computer and are sent when you are back online.",
      "err.E_AUTH": "You need to log in, or your login has expired. Please log in again.",
      "err.E_SYNC_OFF": "Sync is off. Turn the switch on to send.",
      "err.E_CONSENT": "Consent is needed. Confirm all nine items and consent.",
      "err.E_ROSTER": "The operator has not approved you yet, or your participation is paused.",
      "err.E_ERASED": "This account was erased. Ask the operator to join again.",
      "err.E_STALE": "The server state changed. Try again in a moment.",
      "err.E_BUSY": "The server is busy. Try again in a moment.",
      "err.E_FORMAT": "The record format of this app does not match the server. Please update the app.",
      "err.reject": "The server did not accept the records.",
      "err.rejectAt": "{path}, line {line}: {detail}",
      "err.sync_unavailable": "This app is local only. Sync is not set up, so nothing is sent.",
      "local.title": "This app works locally only",
      "local.body": "Your study records stay on this computer and nothing is sent out. Studying works as usual.",
      "local.how": "To turn sync on, enter the repository name from your teacher under 'Connect a course' in the settings. Then you can log in on this screen.",
      "local.open": "Open settings",
      "local.back": "Back to decks",
      "local.details": "Technical details",
      "err.network": "Cannot reach the app. Is it still running?",
      "err.generic": "Something went wrong. Please try again.",
      "err.code": "Error code {code}",
      "demo.title": "Demo simulation",
      "demo.body": "This screen is a demo that lives in memory. Use the buttons to create error states.",
      "demo.offline": "Offline",
      "demo.relogin": "Login expired",
      "demo.reject": "Server refusal",
      "demo.server_sync_off": "Server E_SYNC_OFF",
      "demo.more_lines": "Add 25 lines",
      "demo.login_denied": "Deny next login",
      "demo.login_expired": "Expire next login",
      "demo.erase_done": "Finish erasure",
      "demo.pr_open": "PR waiting for review",
      "demo.pr_pending_approval": "PR pending approval",
      "demo.pr_rejected": "PR rejected",
      "demo.pr_merged": "PR merged",
      "demo.reset": "Back to normal"
    }
  };

  var SERVER_REJECTS = ["E_PATH", "E_AUTHOR", "E_SCHEMA", "E_SEQ", "E_TS", "E_SIZE", "E_APPEND"];
  var DEMO_SCENARIOS = ["offline", "relogin", "reject", "server_sync_off", "more_lines",
    "pr_open", "pr_pending_approval", "pr_rejected", "pr_merged",
    "login_denied", "login_expired", "erase_done", "reset"];
  var PERIODIC_CHOICES = [5, 15, 30, 60];
  var BADGE = { sync_on: "on", sync_off: "off", logged_out: "attention",
    relogin_required: "attention", needs_consent: "attention", consent_outdated: "attention",
    erasure_requested: "attention", erased: "off" };

  /* ---------- helpers ---------- */

  function storageGet(key) {
    try { return window.localStorage.getItem(key); } catch (e) { return null; }
  }
  var prefs = { lang: storageGet("sunreeview.lang") || "auto", theme: storageGet("sunreeview.theme") || "auto" };
  var lang = "ko";

  function detectLanguage(choice) {
    if (choice === "en" || choice === "ko") { return choice; }
    var list = navigator.languages && navigator.languages.length ? navigator.languages : [navigator.language || "ko"];
    return String(list[0]).toLowerCase().indexOf("en") === 0 ? "en" : "ko";
  }

  function t(key, vars) {
    var text = MSG[lang][key];
    if (text === undefined) { text = MSG.en[key]; }
    if (text === undefined) { return key; }
    if (vars) {
      text = text.replace(/\{(\w+)\}/g, function (whole, name) {
        return vars[name] === undefined ? whole : String(vars[name]);
      });
    }
    return text;
  }
  function hasKey(key) { return MSG.en[key] !== undefined; }

  function h(tag, props) {
    var node = document.createElement(tag);
    var entries = Object.entries(props || {});
    for (var i = 0; i < entries.length; i++) {
      var key = entries[i][0];
      var value = entries[i][1];
      if (value === null || value === undefined || value === false) { continue; }
      if (key === "class") { node.className = value; }
      else if (key.indexOf("on") === 0) { node.addEventListener(key.slice(2), value); }
      else { node.setAttribute(key, value === true ? "" : String(value)); }
    }
    for (var j = 2; j < arguments.length; j++) { add(node, arguments[j]); }
    return node;
  }
  function add(node, kid) {
    if (Array.isArray(kid)) { kid.forEach(function (k) { add(node, k); }); }
    else if (kid !== null && kid !== undefined && kid !== false) { node.append(kid); }
  }
  function $(id) { return document.getElementById(id); }
  function clear(node) { while (node.firstChild) { node.removeChild(node.firstChild); } }

  /* ---------- API ---------- */

  function ApiError(status, body) {
    this.status = status;
    this.code = (body && (body.code || body.error)) || "internal_error";
    this.serverMessage = (body && body.message) || "";
    this.detail = (body && body.detail) || null;
  }

  function request(method, url, json) {
    var init = { method: method, headers: {}, credentials: "same-origin" };
    if (json !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(json);
    }
    return fetch(url, init).then(function (response) {
      return response.text().then(function (text) {
        var body = null;
        try { body = text ? JSON.parse(text) : null; } catch (e) { body = null; }
        if (!response.ok) { throw new ApiError(response.status, body); }
        return body;
      });
    }, function () { throw new ApiError(0, { code: "network" }); });
  }

  /* ---------- state ---------- */

  var S = {
    status: null,        // last sync_status() answer
    key: null,           // view key, to move focus when it changes
    refocus: "",         // id of a control to focus once it is enabled again
    login: null,         // {phase, uri, code, expiresAt, total, copied}
    pollTimer: null,
    tickTimer: null,
    consent: null,       // consent_text() answer
    checked: {},         // item id -> true
    declined: false,
    loadError: null,
    courseRepo: null,    // the course this app is connected to (settings of the app; null in the demo)
    actionError: null,
    result: null,        // sync_now() answer
    syncing: false,
    busy: false,
    history: "all",      // consent choice: all (default) or from_now
    statusTimer: null
  };

  function stateOf(status) {
    if (status.state) { return status.state; }
    if (status.logged_in === false) { return "logged_out"; }
    if (status.consented === false) { return "needs_consent"; }
    return status.enabled ? "sync_on" : "sync_off";
  }

  /* ---------- time ---------- */

  function parseTime(value) {
    if (value === null || value === undefined || value === "") { return null; }
    var ms = typeof value === "number" ? (value < 1e12 ? value * 1000 : value) : Date.parse(value);
    return isNaN(ms) ? null : ms;
  }

  function formatLast(value) {
    var ms = parseTime(value);
    if (ms === null) { return t("row.never"); }
    var secs = Math.max(0, Math.round((Date.now() - ms) / 1000));
    var rel;
    if (secs < 60) { rel = t("time.ago.s"); }
    else if (secs < 3600) { rel = t("time.ago.m", { n: Math.round(secs / 60) }); }
    else if (secs < 86400) { rel = t("time.ago.h", { n: Math.round(secs / 3600) }); }
    else { rel = t("time.ago.d", { n: Math.round(secs / 86400) }); }
    var abs;
    try { abs = new Date(ms).toLocaleString(lang === "ko" ? "ko-KR" : "en-GB"); } catch (e) { abs = ""; }
    return abs ? rel + " (" + abs + ")" : rel;
  }

  function formatClock(seconds) {
    var s = Math.max(0, Math.floor(seconds));
    return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
  }

  /* ---------- errors ---------- */

  function errorParts(error) {
    var code = error.code || "internal_error";
    var title;
    var lines = [];
    if (code === "network" || code === "sync_unavailable") { title = t("err." + code); }
    else if (hasKey("err." + code)) { title = t("err." + code); }
    else if (SERVER_REJECTS.indexOf(code) >= 0) { title = t("err.reject", { code: code }); }
    else { title = t("err.generic"); }
    var d = error.detail;
    if (SERVER_REJECTS.indexOf(code) >= 0 && d && typeof d === "object") {
      lines.push(t("err.rejectAt", { path: d.path || "", line: d.line === undefined ? "" : d.line, detail: d.detail || "" }));
    }
    return { code: code, title: title, lines: lines };
  }

  function normalizeStatusError(e) {
    return { code: e.code, detail: e.detail || null, message: e.message || "" };
  }

  function noticeNode(error) {
    var parts = errorParts(error);
    var warn = parts.code === "E_OFFLINE" || parts.code === "E_BUSY";
    return h("div", { class: "notice " + (warn ? "warn" : "error"), role: "alert" },
      h("p", { class: "notice-title" }, parts.title),
      parts.lines.map(function (line) { return h("p", { class: "notice-line" }, h("code", {}, line)); }),
      h("p", { class: "notice-code small" }, t("err.code", { code: parts.code })));
  }

  /* ---------- toasts ---------- */

  function toast(text, isError) {
    var node = h("div", { class: "toast" + (isError ? " error" : "") }, text);
    $("toasts").append(node);
    window.setTimeout(function () { node.remove(); }, 4000);
  }

  /* ---------- rendering ---------- */

  // Sync is not set up in this build: a calm explanation, no error and no retry button.
  function localOnlyNode(error) {
    return h("div", { class: "local-only" },
      h("h2", {}, t("local.title")),
      h("p", {}, t("local.body")),
      h("p", { class: "muted" }, t("local.how")),
      h("p", { class: "row" },
        h("a", { class: "btn primary", href: "/#/settings" }, t("local.open")),
        h("a", { class: "btn", href: "/" }, t("local.back"))),
      h("details", { class: "small muted" },
        h("summary", {}, t("local.details")),
        h("code", {}, t("err.code", { code: error.code }))));
  }

  // render() rebuilds the page, so remember which control had focus and give it back afterwards.
  function focusedId() {
    var active = document.activeElement;
    var main = $("main");
    return active && active.id && main.contains(active) ? active.id : "";
  }

  // The status card is rebuilt on every poll, so it is not a live region itself. This small
  // hidden line is updated only when its text really changes, which keeps a screen reader quiet.
  function announceStatus(text) {
    var line = $("status-live");
    if (line.textContent !== text) { line.textContent = text; }
  }

  function render() {
    var focusId = focusedId();
    if (focusId && focusId !== S.refocus) { S.refocus = ""; }   // the user moved on: do not steal focus later
    focusId = focusId || S.refocus;
    renderPage();
    var again = focusId ? document.getElementById(focusId) : null;
    if (!again) { return; }
    if (again.disabled) {   // wait for the button to be enabled again (sync running)
      if (!S.syncing) { S.refocus = ""; }
      return;
    }
    S.refocus = "";
    var current = document.activeElement;
    // Keep a focus that render already moved on purpose (the new step's heading).
    if (!current || current === document.body || !$("main").contains(current)) { again.focus(); }
  }

  function renderPage() {
    var status = S.status;
    clear($("view"));
    clear($("status-card"));
    clear($("notice-area"));
    clear($("demo-panel"));
    $("demo-panel").hidden = true;
    if (!status) {
      if (S.loadError && S.loadError.code === "sync_unavailable") {
        $("status-card").append(localOnlyNode(S.loadError));
      } else if (S.loadError) {
        // Local-only build: the permanent public warning still shows, in the otherwise empty card.
        $("status-card").append(h("p", { class: "notice warn public-note", id: "public-warning" }, t("warn.public")));
        $("notice-area").append(noticeNode(S.loadError));
        $("view").append(h("button", { type: "button", class: "btn", onclick: refresh }, t("common.retry")));
      } else {
        $("status-card").append(h("p", { class: "muted" }, t("loading")));
      }
      return;
    }
    var state = stateOf(status);
    renderStatusCard(status, state);
    announceStatus(t("state." + state) + (status.syncing ? ". " + t("row.syncing") : ""));
    var shown = S.actionError || (status.error ? normalizeStatusError(status.error) : null);
    if (shown) { $("notice-area").append(noticeNode(shown)); }
    var key = state + (S.login ? ":login" : "") + (S.declined && state === "needs_consent" ? ":declined" : "");
    var view = $("view");
    if (state === "logged_out" || state === "relogin_required" || state === "erased") {
      view.append(loginView(state));
    } else if (state === "needs_consent" || state === "consent_outdated") {
      view.append(S.declined ? declinedView() : consentView(state));
    } else if (state === "sync_on" || state === "sync_off") {
      add(view, [controlsView(status, state), joinCodeView(status), reviewView(status), eraseView(), logoutView()]);
    } else if (state === "erasure_requested") {
      view.append(h("div", { class: "panel" }, h("p", {}, t("erase.requested"))), logoutView());
    } else {
      view.append(h("div", { class: "panel" }, h("p", {}, t("err.generic"))));
    }
    if (status.demo) { renderDemo(); }
    if (S.key !== null && S.key !== key) {
      var heading = view.querySelector("h2");
      if (heading) { heading.setAttribute("tabindex", "-1"); heading.focus(); }
    }
    S.key = key;
  }

  function row(label, value) {
    return [h("dt", {}, label), h("dd", {}, value)];
  }

  function renderStatusCard(status, state) {
    var online = status.online !== false;
    var badge = BADGE[state] || "off";
    var label = t("state." + state);
    var glyph = { on: "●", off: "○", attention: "▲" }[badge];
    var head = h("div", { class: "status-head" },
      h("span", { class: "status-badge " + badge, "aria-hidden": "true" }, glyph),
      h("h2", { class: "status-label", id: "status-label" }, label));
    var rows = [];
    if (status.login) { rows.push(row(t("row.account"), status.login)); }
    if (status.consent_version) { rows.push(row(t("row.consent"), status.consent_version)); }
    if (state === "sync_on" || state === "sync_off") {
      rows.push(row(t("row.last"), formatLast(status.last_sync_at)));
      rows.push(row(t("row.pending"), status.pending_lines ? t("row.lines", { n: status.pending_lines }) : t("row.none")));
      if (status.sealed_lines) { rows.push(row(t("row.sealed"), t("row.lines", { n: status.sealed_lines }))); }
    }
    var card = $("status-card");
    card.setAttribute("aria-labelledby", "status-label");
    card.append(head);
    if (!online) { card.append(h("p", { class: "offline-flag" }, h("span", { "aria-hidden": "true" }, "▲ "), t("state.offline"))); }
    if (rows.length) { card.append(h("dl", { class: "summary status-rows" }, rows)); }
    if (status.syncing) {
      card.append(h("p", { class: "working", id: "status-syncing" }, h("span", { class: "spinner", "aria-hidden": "true" }), t("row.syncing")));
    }
    card.append(h("p", { class: "notice warn public-note", id: "public-warning" }, t("warn.public")));
  }

  /* ----- operator review: pull request, approval, rejection codes ----- */

  function codeText(code) { return hasKey("code." + code) ? t("code." + code) : t("code.unknown"); }

  // A rejected PR needs a fix first, so the delay hint is only prominent while a PR waits for the merge.
  function waitingForMerge(status) {
    return Boolean(status.pr_number && status.pr_pending && !status.rejected);
  }

  function reviewView(status) {
    var wrap = h("section", { class: "panel review", id: "review", "aria-labelledby": "review-title" },
      h("h2", { id: "review-title" }, t("review.title")));
    var n = status.pr_number;
    var safeUrl = typeof status.pr_url === "string" && /^https:\/\//.test(status.pr_url);
    if (!n && !status.merged_prs) {
      wrap.append(h("p", { class: "muted", id: "review-none" }, t("review.none")));
      return wrap;
    }
    if (n && status.pr_pending) {
      wrap.append(h("p", { id: "review-open" }, t("review.open", { n: n }), " ",
        safeUrl ? h("a", { href: status.pr_url, target: "_blank", rel: "noopener noreferrer", id: "review-link" }, t("review.link", { n: n })) : null));
    }
    if (waitingForMerge(status)) {
      wrap.append(h("p", { class: "notice warn", id: "merge-delay-open" }, t("merge.delay")));
    }
    if (status.pending_approval) {
      wrap.append(h("p", { class: "notice warn", id: "review-pending" }, t("review.pending")));
    }
    if (status.rejected) {
      var codes = Array.isArray(status.reject_codes) ? status.reject_codes : [];
      wrap.append(h("div", { class: "notice error", id: "review-rejected", role: "alert" },
        h("p", { class: "notice-title" }, t("review.rejected")),
        codes.length ? h("p", { class: "small" }, t("review.codes")) : null,
        h("ul", { class: "code-list" }, codes.map(function (code) {
          return h("li", {}, h("code", {}, String(code)), " ", codeText(code));
        }))));
    }
    if (status.merged_prs) {
      wrap.append(h("p", { class: "muted", id: "review-merged" }, h("span", { "aria-hidden": "true" }, "✓ "), t("review.merged", { n: status.merged_prs })));
    }
    return wrap;
  }

  /* ----- join code (open enrollment) ----- */

  // One self-contained panel: when the course connection item arrives, move this call there.
  function joinCodeView(status) {
    if (status.join_code_set === undefined || status.roster === "active") { return null; }
    var input = h("input", { type: "password", id: "join-code", class: "input", autocomplete: "off",
      spellcheck: "false", maxlength: "200", "aria-describedby": "join-desc" });
    var button = h("button", { type: "button", class: "btn", id: "join-save" }, t("join.save"));
    var note = h("p", { class: "muted small", id: "join-note", "aria-live": "polite" },
      status.join_code_set ? t("join.have") : "");
    button.addEventListener("click", function () { saveJoinCode(input, button, note); });
    return h("section", { class: "panel", id: "join-panel", "aria-labelledby": "join-title" },
      h("h2", { id: "join-title" }, t("join.title")),
      h("p", { class: "muted", id: "join-desc" }, t("join.body")),
      h("label", { for: "join-code", class: "field-label" }, t("join.label")),
      h("div", { class: "row" }, input, button), note);
  }

  function saveJoinCode(input, button, note) {
    var code = input.value;
    input.value = "";   // the code leaves the page at once; only the server calculation sees it
    if (!code.trim()) { note.textContent = t("join.empty"); return; }
    button.disabled = true;
    note.textContent = t("join.saving");
    request("POST", "/api/sync/join-code", { code: code }).then(function () {
      toast(t("join.done"));
      refresh();
    }, function (error) {
      button.disabled = false;
      note.textContent = "";
      S.actionError = error;
      render();
    });
  }

  /* ----- login ----- */

  function loginView(state) {
    var wrap = h("section", { class: "panel", "aria-labelledby": "login-title" });
    wrap.append(h("h2", { id: "login-title" }, t("login.title")));
    if (state === "relogin_required") { wrap.append(h("p", { class: "notice warn" }, t("login.expiredBanner"))); }
    if (state === "erased") { wrap.append(h("p", {}, t("erase.done"))); }
    if (S.courseRepo) { wrap.append(h("p", { class: "muted", id: "login-course" }, t("login.course", { repo: S.courseRepo }))); }
    wrap.append(h("p", { class: "muted" }, t("login.intro")));
    var login = S.login;
    if (!login) {
      wrap.append(h("button", { type: "button", class: "btn primary big", id: "login-start", onclick: startLogin }, t("login.button")));
      return wrap;
    }
    if (login.phase === "starting") {
      wrap.append(h("p", { class: "working" }, h("span", { class: "spinner", "aria-hidden": "true" }), t("login.starting")));
      return wrap;
    }
    if (login.phase === "expired" || login.phase === "denied" || login.phase === "error") {
      wrap.append(h("div", { class: "notice " + (login.phase === "denied" ? "error" : "warn"), role: "alert" },
        h("p", {}, t("login." + login.phase))));
      wrap.append(h("button", { type: "button", class: "btn primary", id: "login-restart", onclick: startLogin }, t("login.newCode")));
      return wrap;
    }
    var codeBox = h("div", { class: "code-box", id: "user-code", "aria-label": t("login.code") }, login.code);
    var remain = h("span", { id: "login-remaining" }, "");
    var bar = h("progress", { id: "login-progress", max: String(login.total), value: "0", "aria-hidden": "true" });
    var copyState = h("span", { class: "copy-state small", id: "copy-state", role: "status" }, "");
    var safeUri = /^https:\/\//.test(login.uri || "");
    wrap.append(
      h("ol", { class: "steps" }, h("li", {}, t("login.step1")), h("li", {}, t("login.step2")), h("li", {}, t("login.step3"))),
      h("div", { class: "login-grid" },
        h("div", {},
          h("div", { class: "field-label" }, t("login.address")),
          h("div", { class: "address-box", id: "login-uri" }, login.uri),
          h("div", { class: "row" },
            safeUri ? h("a", { class: "btn", href: login.uri, target: "_blank", rel: "noopener noreferrer" }, t("login.open")) : null,
            h("button", { type: "button", class: "btn", onclick: function () { copyText(login.uri, copyState); } }, t("login.copyAddress")))),
        h("div", {},
          h("div", { class: "field-label" }, t("login.code")),
          codeBox,
          h("div", { class: "row" },
            h("button", { type: "button", class: "btn primary", id: "copy-code", onclick: function () { copyText(login.code, copyState); } }, t("login.copyCode"))))),
      copyState,
      h("div", { class: "wait-box" },
        h("p", { class: "working" }, h("span", { class: "spinner", "aria-hidden": "true" }), t("login.waiting")),
        bar,
        h("p", { class: "muted small" }, remain)),
      h("button", { type: "button", class: "btn ghost", id: "login-cancel", onclick: cancelLogin }, t("login.cancel")));
    updateCountdown();
    return wrap;
  }

  function copyText(text, stateNode) {
    function done(ok) { stateNode.textContent = ok ? t("login.copied") : t("login.copyFailed"); }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () { done(true); }, function () { done(false); });
    } else { done(false); }
  }

  function updateCountdown() {
    var login = S.login;
    var remain = $("login-remaining");
    if (!login || login.phase !== "waiting" || !remain) { return; }
    var left = Math.max(0, (login.expiresAt - Date.now()) / 1000);
    remain.textContent = t("login.remaining", { time: formatClock(left) });
    var bar = $("login-progress");
    if (bar) { bar.value = Math.max(0, login.total - left); }
    if (left <= 0) { stopLogin("expired"); }
  }

  function stopTimers() {
    window.clearTimeout(S.pollTimer);
    window.clearInterval(S.tickTimer);
    S.pollTimer = null;
    S.tickTimer = null;
  }

  function stopLogin(phase) {
    stopTimers();
    if (phase) { S.login = Object.assign({}, S.login, { phase: phase }); } else { S.login = null; }
    render();
  }

  function cancelLogin() { stopLogin(null); }

  function startLogin() {
    stopTimers();
    S.actionError = null;
    S.login = { phase: "starting" };
    render();
    request("POST", "/api/sync/login/start").then(function (data) {
      var total = Math.max(1, Number(data.expires_in) || 900);
      S.login = { phase: "waiting", uri: String(data.verification_uri || ""), code: String(data.user_code || ""),
        total: total, expiresAt: Date.now() + total * 1000 };
      var interval = Math.max(1, Number(data.interval) || 5);
      S.tickTimer = window.setInterval(updateCountdown, 1000);
      render();
      schedulePoll(interval);
      var copy = $("copy-code");
      if (copy) { copy.focus(); }
    }, function (error) {
      S.login = null;
      S.actionError = error;
      render();
    });
  }

  function schedulePoll(interval) {
    S.pollTimer = window.setTimeout(function () {
      request("GET", "/api/sync/login/poll").then(function (data) {
        if (!S.login || S.login.phase !== "waiting") { return; }
        if (data.status === "pending") { schedulePoll(interval); }
        else if (data.status === "ok") { stopTimers(); S.login = null; S.declined = false; refresh(); }
        else if (data.status === "denied") { stopLogin("denied"); }
        else { stopLogin("expired"); }
      }, function (error) {
        if (!S.login) { return; }
        stopLogin("error");
        S.actionError = error;
        render();
      });
    }, interval * 1000);
  }

  /* ----- consent ----- */

  function itemLabel(item) {
    var id = typeof item === "string" ? item : (item && item.id) || "";
    var name = hasKey("item." + id) ? t("item." + id) : (item && item.label) || id;
    var desc = hasKey("item." + id + ".d") ? t("item." + id + ".d") : (item && item.description) || "";
    return { id: id, name: name, desc: desc };
  }

  function consentView(state) {
    var wrap = h("section", { class: "panel consent", "aria-labelledby": "consent-title" });
    /* Profile P: the public warning is the first thing on the page, never collapsed. */
    wrap.append(h("div", { class: "notice warn consent-public", role: "alert", id: "consent-public" },
      h("h3", { class: "consent-public-title" }, t("consent.public.title")),
      h("ul", {}, ["l1", "l2", "l3", "l4", "l5"].map(function (k) { return h("li", {}, t("consent.public." + k)); }))));
    wrap.append(h("h2", { id: "consent-title" }, t("consent.title")));
    if (state === "consent_outdated") { wrap.append(h("p", { class: "notice warn" }, t("consent.outdated"))); }
    var data = S.consent;
    if (!data) {
      wrap.append(h("p", { class: "working" }, h("span", { class: "spinner", "aria-hidden": "true" }), t("loading")));
      request("GET", "/api/sync/consent").then(function (d) { S.consent = d; render(); }, function (e) { S.actionError = e; render(); });
      return wrap;
    }
    wrap.append(h("p", {}, t("consent.intro")));
    wrap.append(h("div", { class: "info-grid" },
      h("div", { class: "info" }, h("h3", {}, t("consent.who.title")), h("p", {}, t("consent.who.body"))),
      h("div", { class: "info" }, h("h3", {}, t("consent.never.title")), h("p", {}, t("consent.never.body")))));

    var items = (data.items || []).map(itemLabel);
    var counter = h("p", { class: "consent-count", id: "consent-count", role: "status" }, "");
    var accept = h("button", { type: "button", class: "btn primary big", id: "consent-accept", disabled: true, onclick: function () { grantConsent(items); } }, t("consent.accept"));
    function refreshChecks() {
      var n = items.filter(function (i) { return S.checked[i.id]; }).length;
      counter.textContent = t("consent.count", { n: n });
      accept.disabled = n !== items.length || items.length === 0;
    }
    var list = h("ul", { class: "item-list", "aria-label": t("consent.items") });
    items.forEach(function (item, index) {
      var box = h("input", { type: "checkbox", id: "item-" + item.id, class: "item-check" });
      box.checked = !!S.checked[item.id];
      box.addEventListener("change", function () { S.checked[item.id] = box.checked; refreshChecks(); });
      list.append(h("li", { class: "item" },
        h("span", { class: "item-no", "aria-hidden": "true" }, String(index + 1)),
        h("div", { class: "item-text" },
          h("div", { class: "item-name" }, item.name, " ", h("code", { class: "item-id" }, item.id)),
          h("div", { class: "muted small" }, item.desc)),
        h("label", { class: "item-confirm", for: "item-" + item.id }, box, h("span", {}, t("consent.confirm")))));
    });
    wrap.append(h("h3", { class: "section-h" }, t("consent.items")), list);

    wrap.append(h("h3", { class: "section-h" }, t("consent.sample.title")),
      h("p", { class: "muted small" }, t("consent.sample.body")),
      h("pre", { class: "codeblock", tabindex: "0", "aria-label": t("consent.sample.title") }, h("code", { id: "sample-line" }, data.sample_line || "")));

    var pv = data.preview && typeof data.preview === "object" ? data.preview : null;
    var preview = typeof data.preview === "string" ? data.preview : (pv && pv.head && pv.head.length ? pv.head.join("\n") + "\n" : "");
    var bytes = pv ? (Number(pv.unsent_bytes) || 0) : (preview ? new TextEncoder().encode(preview).length : 0);
    var pastLines = pv ? (Number(pv.unsent_lines) || 0) : (preview ? preview.split("\n").length - 1 : 0);
    wrap.append(h("h3", { class: "section-h" }, t("consent.preview.title")),
      h("p", { class: "muted small" }, preview ? t("consent.preview.body", { n: bytes }) : t("consent.preview.none")));
    if (preview) {
      wrap.append(h("pre", { class: "codeblock", tabindex: "0", "aria-label": t("consent.preview.title") }, h("code", { id: "preview-bytes" }, preview)));
    }
    wrap.append(historyChoice(pastLines));
    if (data.version) { wrap.append(h("p", { class: "muted small" }, t("consent.version", { v: data.version }))); }
    wrap.append(counter,
      h("div", { class: "row actions" }, accept,
        h("button", { type: "button", class: "btn", id: "consent-decline", onclick: function () { S.declined = true; render(); } }, t("consent.decline"))));
    refreshChecks();
    return wrap;
  }

  /* The first-login choice: send the records so far too (default) or only from now on. */
  function historyChoice(lines) {
    function option(value, label, note) {
      var input = h("input", { type: "radio", name: "history", id: "history-" + value, value: value });
      input.checked = S.history === value;
      input.addEventListener("change", function () { S.history = value; });
      return h("li", {}, h("label", { class: "check-line", for: "history-" + value }, input,
        h("span", {}, h("strong", {}, label), h("span", { class: "muted small block" }, note))));
    }
    return h("fieldset", { class: "history-choice", id: "history-choice" },
      h("legend", { class: "section-h" }, t("history.title")),
      h("ul", { class: "plain-list" },
        option("all", t("history.all"), t("history.allNote", { n: lines })),
        option("from_now", t("history.fromNow"), t("history.fromNowNote", { n: lines }))));
  }

  function declinedView() {
    return h("section", { class: "panel", "aria-labelledby": "declined-title" },
      h("h2", { id: "declined-title" }, t("consent.declined.title")),
      h("p", {}, t("consent.declined.body")),
      h("div", { class: "row" },
        h("button", { type: "button", class: "btn", onclick: function () { S.declined = false; render(); } }, t("consent.declined.again")),
        h("button", { type: "button", class: "btn ghost", onclick: doLogout }, t("logout.button"))));
  }

  function grantConsent(items) {
    S.actionError = null;
    guarded(request("POST", "/api/sync/consent", { items: items.map(function (i) { return i.id; }), history: S.history }), function (status) {
      S.status = status;
      S.checked = {};
      toast(t("consent.accepted"));
    });
  }

  /* ----- controls ----- */

  function controlsView(status, state) {
    var on = state === "sync_on";
    var sw = h("button", { type: "button", class: "switch", role: "switch", id: "sync-switch",
      "aria-checked": on ? "true" : "false", "aria-describedby": "switch-desc", onclick: onSwitch },
      h("span", { class: "switch-track", "aria-hidden": "true" }, h("span", { class: "switch-thumb" })),
      h("span", { class: "switch-label" }, t("ctl.switch") + ": " + (on ? "ON" : "OFF")));
    var now = h("button", { type: "button", class: "btn primary", id: "sync-now", onclick: doSyncNow }, S.syncing ? t("ctl.nowBusy") : t("ctl.now"));
    if (S.syncing || !on) { now.disabled = true; }
    var wrap = h("section", { class: "panel", "aria-labelledby": "ctl-title" },
      h("h2", { id: "ctl-title" }, t("ctl.title")),
      h("div", { class: "switch-row" }, sw),
      h("p", { class: "muted", id: "switch-desc" }, on ? t("ctl.on") : t("ctl.off") + " " + t("ctl.offNote")),
      h("div", { class: "row" }, now, on ? null : h("span", { class: "muted small" }, t("ctl.nowOff"))));
    if (S.syncing) { wrap.append(h("p", { class: "working" }, h("span", { class: "spinner", "aria-hidden": "true" }), t("ctl.nowBusy"))); }
    wrap.append(h("h3", { class: "section-h" }, t("when.title")), h("p", { class: "muted", id: "when-body" }, t("when.body")));
    if (!waitingForMerge(status)) { wrap.append(h("p", { class: "muted small", id: "merge-delay-note" }, t("merge.delay"))); }
    if (status.periodic_min !== undefined) { wrap.append(periodicControl(status)); }
    var out = h("div", { id: "sync-result", "aria-live": "polite" });
    if (S.result) { out.append(resultNode(S.result)); }
    wrap.append(out);
    return wrap;
  }

  function periodicControl(status) {
    var current = status.periodic_minutes || 0;
    var choices = PERIODIC_CHOICES.slice();
    if (current && choices.indexOf(current) < 0) { choices.push(current); }
    var select = h("select", { id: "periodic", class: "input compact" },
      h("option", { value: "0" }, t("periodic.off")),
      choices.map(function (n) { return h("option", { value: String(n) }, t("periodic.n", { n: n })); }));
    select.value = String(current);
    select.addEventListener("change", function () {
      var minutes = Number(select.value) || null;
      guarded(request("POST", "/api/sync/schedule", { minutes: minutes }), function (data) { S.status = data; });
    });
    return h("div", { class: "periodic" },
      h("label", { for: "periodic", class: "field-label" }, t("periodic.label")), select,
      h("p", { class: "muted small" }, t("periodic.note", { n: status.periodic_min })));
  }

  function resultNode(r) {
    var sent = Number(r.sent_lines) || 0;
    var merged = r.merged && hasKey("result.merged." + r.merged) ? t("result.merged." + r.merged) : "";
    var parts = [];
    if (sent) {
      parts.push(t("result.files", { n: r.files || 0 }), t("result.bytes", { n: r.bytes || 0 }));
      if (merged) { parts.push(merged); }
    }
    return h("div", { class: "result" },
      h("h3", { class: "section-h" }, t("result.title")),
      h("p", { class: "result-main" }, h("span", { "aria-hidden": "true" }, "✓ "), sent ? t("result.sent", { n: sent }) : t("result.none")),
      parts.length ? h("p", { class: "muted small" }, parts.join(" · ")) : null);
  }

  function onSwitch() {
    var on = stateOf(S.status) === "sync_on";
    if (on) { openOffDialog(); return; }
    S.actionError = null;
    guarded(request("POST", "/api/sync/enable", { enabled: true }), function (status) { S.status = status; });
  }

  function doSyncNow() {
    S.actionError = null;
    S.syncing = true;
    S.refocus = "sync-now";   // the button is disabled while syncing; focus returns when it is enabled
    render();
    request("POST", "/api/sync/now").then(function (data) {
      S.syncing = false;
      S.result = data;
      refresh();
    }, function (error) {
      S.syncing = false;
      S.result = null;
      S.actionError = error;
      refresh();
    });
  }

  /* ----- dialogs ----- */

  function openDialog(dialog, build) {
    clear(dialog);
    build(dialog);
    if (!dialog.open) { dialog.showModal(); }
  }

  function openOffDialog() {
    var dialog = $("off-dialog");
    var pending = (S.status && S.status.pending_lines) || 0;
    openDialog(dialog, function (d) {
      d.setAttribute("aria-labelledby", "off-title");
      d.append(h("div", { class: "dialog-body" },
        h("h2", { id: "off-title" }, t("off.title")),
        h("p", { class: "notice warn" }, h("strong", {}, t("off.warn"))),
        h("p", {}, pending ? t("off.unsent", { n: pending }) : t("off.unsent0")),
        h("p", { class: "muted" }, t("off.keepLocal")),
        h("div", { class: "dialog-actions" },
          h("button", { type: "button", class: "btn", id: "off-cancel", onclick: function () { dialog.close(); } }, t("off.cancel")),
          pending ? h("button", { type: "button", class: "btn", id: "off-send", onclick: function () { dialog.close(); sendThenOff(); } }, t("off.sendThenOff")) : null,
          h("button", { type: "button", class: "btn primary", id: "off-confirm", onclick: function () { dialog.close(); turnOff(); } }, t("off.off")))));
      window.setTimeout(function () { $("off-cancel").focus(); }, 0);
    });
  }

  function turnOff() {
    S.actionError = null;
    guarded(request("POST", "/api/sync/enable", { enabled: false }), function (status) { S.status = status; });
  }

  function sendThenOff() {
    S.actionError = null;
    S.syncing = true;
    render();
    request("POST", "/api/sync/now").then(function (data) {
      S.syncing = false;
      S.result = data;
      turnOff();
    }, function (error) {
      S.syncing = false;
      S.actionError = error;  // the switch stays on: nothing was lost
      refresh();
    });
  }

  function eraseView() {
    return h("section", { class: "panel danger", "aria-labelledby": "erase-title-h" },
      h("h2", { id: "erase-title-h" }, t("erase.title")),
      h("p", {}, t("erase.body")),
      h("p", { class: "muted small" }, t("erase.limit")),
      h("button", { type: "button", class: "btn danger", id: "erase-open", onclick: openEraseDialog }, t("erase.button")));
  }

  function openEraseDialog() {
    var dialog = $("erase-dialog");
    openDialog(dialog, function (d) {
      d.setAttribute("aria-labelledby", "erase-title");
      d.append(h("div", { class: "dialog-body" },
        h("h2", { id: "erase-title" }, t("erase.step1")),
        h("p", {}, t("erase.step1b")),
        h("p", { class: "muted" }, t("erase.limit")),
        h("div", { class: "dialog-actions" },
          h("button", { type: "button", class: "btn", id: "erase-cancel", onclick: function () { dialog.close(); } }, t("common.cancel")),
          h("button", { type: "button", class: "btn danger", id: "erase-next", onclick: function () { eraseStepTwo(dialog); } }, t("erase.next")))));
      window.setTimeout(function () { $("erase-cancel").focus(); }, 0);
    });
  }

  function eraseStepTwo(dialog) {
    clear(dialog);
    var send = h("button", { type: "button", class: "btn danger", id: "erase-send", disabled: true, onclick: function () {
      dialog.close();
      S.actionError = null;
      guarded(request("POST", "/api/sync/erasure", { confirm: true }), function (status) {
        S.status = status;
        toast(t("erase.sent"));
      });
    } }, t("erase.send"));
    var check = h("input", { type: "checkbox", id: "erase-check" });
    check.addEventListener("change", function () { send.disabled = !check.checked; });
    dialog.append(h("div", { class: "dialog-body" },
      h("h2", { id: "erase-title" }, t("erase.step2")),
      h("label", { class: "check-line", for: "erase-check" }, check, h("span", {}, t("erase.check"))),
      h("div", { class: "dialog-actions" },
        h("button", { type: "button", class: "btn", id: "erase-cancel2", onclick: function () { dialog.close(); } }, t("common.cancel")),
        send)));
    check.focus();
  }

  function logoutView() {
    return h("section", { class: "panel", "aria-labelledby": "logout-title" },
      h("h2", { id: "logout-title" }, t("logout.title")),
      h("p", { class: "muted" }, t("logout.body")),
      h("button", { type: "button", class: "btn", id: "logout-button", onclick: doLogout }, t("logout.button")));
  }

  function doLogout() {
    S.actionError = null;
    stopTimers();
    S.login = null;
    S.result = null;
    S.declined = false;
    request("POST", "/api/sync/logout").then(function () { toast(t("logout.done")); refresh(); }, function (error) {
      S.actionError = error;
      refresh();
    });
  }

  /* ----- demo panel ----- */

  function renderDemo() {
    var panel = $("demo-panel");
    panel.hidden = false;
    panel.append(h("h2", { id: "demo-title" }, t("demo.title")), h("p", { class: "muted small" }, t("demo.body")),
      h("div", { class: "row wrap" }, DEMO_SCENARIOS.map(function (name) {
        return h("button", { type: "button", class: "btn", "data-scenario": name, onclick: function () { simulate(name); } }, t("demo." + name));
      })));
  }

  function simulate(name) {
    request("POST", "/api/sync/demo", { scenario: name }).then(function () {
      S.actionError = null;
      if (name === "reset") { S.result = null; }
      refresh();
    }, function (error) { S.actionError = error; render(); });
  }

  /* ---------- plumbing ---------- */

  function guarded(promise, onOk) {
    return promise.then(function (data) { onOk(data); S.actionError = null; render(); }, function (error) {
      S.actionError = error;
      refresh();
    });
  }

  var refreshSeq = 0;

  function refresh() {
    var seq = ++refreshSeq;
    return request("GET", "/api/sync/status").then(function (status) {
      if (seq !== refreshSeq) { return; }  // a newer answer is on its way: drop this stale one
      S.status = status;
      S.loadError = null;
      window.clearTimeout(S.statusTimer);
      if (status.syncing && !S.syncing) { S.statusTimer = window.setTimeout(refresh, 1500); }
      if (stateOf(status) !== "needs_consent" && stateOf(status) !== "consent_outdated") { S.consent = null; }
      render();
    }, function (error) {
      if (seq !== refreshSeq) { return; }
      S.loadError = error;
      if (error.code === "sync_unavailable" || !S.status) { S.status = null; }
      S.actionError = S.status ? error : null;
      render();
    });
  }

  function applyStatic() {
    document.documentElement.lang = lang;
    document.title = t("title") + " - sunReeview";
    $("skip-link").textContent = t("skip");
    $("page-title").textContent = t("title");
    $("page-lead").textContent = t("lead");
  }

  function applyTheme() {
    if (prefs.theme === "auto") { document.documentElement.removeAttribute("data-theme"); }
    else { document.documentElement.setAttribute("data-theme", prefs.theme); }
  }

  function applyLanguage() {
    lang = detectLanguage(prefs.lang);
    applyStatic();
  }

  // Language and theme are chosen in the shared top bar (chrome.js), which fires this event.
  window.addEventListener("sunreeview:prefs", function () {
    prefs.lang = storageGet("sunreeview.lang") || "auto";
    prefs.theme = storageGet("sunreeview.theme") || "auto";
    applyTheme();
    applyLanguage();
    ["off-dialog", "erase-dialog"].forEach(function (id) { if ($(id).open) { $(id).close(); } });
    render();
  });

  function loadCourse() {
    // Only the real app has this route; a failure just leaves the line out.
    return request("GET", "/api/course").then(function (view) {
      S.courseRepo = view && view.sync && view.sync.ready ? view.sync.operator_repo : null;
      render();
    }, function () { S.courseRepo = null; });
  }

  applyTheme();
  applyLanguage();
  render();
  refresh();
  loadCourse();
})();
