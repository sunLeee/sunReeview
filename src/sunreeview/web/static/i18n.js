/* Strings of the UI in English and Korean, and the language choice. */
"use strict";

(function () {
  var messages = {
    en: {
      "a11y.skip": "Skip to content",
      "nav.import": "Import",
      "nav.settings": "Settings",
      "common.close": "Close",
      "common.retry": "Try again",
      "common.loading": "Loading...",
      "decks.title": "Decks",
      "decks.new": "New",
      "decks.learn": "Learn",
      "decks.review": "Review",
      "decks.study": "Study",
      "decks.studyMore": "Study more",
      "decks.done": "Done",
      "decks.studyLabel": "Study {name}",
      "decks.cards": "{n} cards",
      "decks.doneToday": "Done for today",
      "decks.nextDue": "Next card in {when}",
      "today.greet.morning": "Good morning",
      "today.greet.afternoon": "Good afternoon",
      "today.greet.evening": "Good evening",
      "today.greet.night": "Rest well soon",
      "today.remaining": "{n} cards left today",
      "today.one": "{n} card left today",
      "today.none": "You are done for today",
      "decks.empty.title": "No decks yet",
      "decks.empty.body": "Import an Anki package, a CSV file or a folder to begin.",
      "decks.empty.formats": "Formats you can import",
      "decks.empty.action": "Import a deck",
      "study.back": "Decks",
      "study.show": "Show answer",
      "study.again": "Again",
      "study.hard": "Hard",
      "study.good": "Good",
      "study.easy": "Easy",
      "study.hint.space": "Show answer / Good",
      "study.hint.rate": "Rate",
      "study.hint.back": "Back to decks",
      "study.frame": "Card",
      "study.rate": "{name}, next in {when}",
      "done.title": "Well done!",
      "done.body": "You have finished this deck for now.",
      "done.studied": "You studied {n} cards this time.",
      "done.next": "The next card comes in {when}.",
      "done.back": "Back to decks",
      "done.again": "Check for more cards",
      "import.title": "Import",
      "import.intro": "Choose a file. The format is detected automatically.",
      "import.choose": "Choose file",
      "import.drop": "or drop a file here",
      "import.pathEmpty": "Enter a path first.",
      "import.formats": "Supported: Anki packages (.apkg), CSV and TSV text, JSON and local deck folders.",
      "import.pathSummary": "Import a folder or a file by its path",
      "import.pathLabel": "Path on this computer",
      "import.pathButton": "Import",
      "import.working": "Importing...",
      "import.tooBig": "This file is larger than {max} MiB.",
      "import.sum.added": "Added {n} notes.",
      "import.sum.added1": "Added 1 note.",
      "import.sum.none": "No new notes were added.",
      "import.study": "Study now",
      "import.format": "Format",
      "import.decks": "Decks",
      "import.added": "Notes added",
      "import.skipped": "Notes skipped",
      "import.updated": "Notes updated",
      "import.media": "Media files added",
      "import.warnings": "Warnings ({n})",
      "import.another": "Import another",
      "import.failed": "The import failed.",
      "import.code": "Reason code: {code}",
      "fmt.apkg-v11": "Anki package (.apkg, older format)",
      "fmt.apkg-v18": "Anki package (.apkg)",
      "fmt.csv": "CSV text",
      "fmt.tsv": "TSV text",
      "fmt.text": "Anki text file",
      "fmt.json": "JSON",
      "fmt.folder": "Deck folder",
      "settings.title": "Settings",
      "settings.language": "Language",
      "settings.theme": "Theme",
      "settings.languageHint": "The language of the app.",
      "settings.themeHint": "Light, dark or the system setting.",
      "settings.auto": "Automatic",
      "settings.light": "Light",
      "settings.dark": "Dark",
      "err.title": "Something went wrong",
      "err.screen.generic": "An unexpected error occurred. Try again in a moment.",
      "err.generic": "Something went wrong. Please try again.",
      "err.stale": "That card had changed. Showing the current card.",
      "err.network": "Cannot reach the app. Is it still running?",
      "err.backend_unavailable": "No collection is open yet. Start the app with --demo to try the study screen.",
      "err.import_failed": "The file could not be read."
    },
    ko: {
      "a11y.skip": "본문으로 건너뛰기",
      "nav.import": "가져오기",
      "nav.settings": "설정",
      "common.close": "닫기",
      "common.retry": "다시 시도",
      "common.loading": "불러오는 중...",
      "decks.title": "덱",
      "decks.new": "새 카드",
      "decks.learn": "학습 중",
      "decks.review": "복습",
      "decks.study": "학습 시작",
      "decks.studyMore": "더 공부하기",
      "decks.done": "완료",
      "decks.studyLabel": "{name} 학습 시작",
      "decks.cards": "카드 {n}장",
      "decks.doneToday": "오늘은 모두 마쳤습니다",
      "decks.nextDue": "다음 카드는 {when} 뒤",
      "today.greet.morning": "좋은 아침입니다",
      "today.greet.afternoon": "좋은 오후입니다",
      "today.greet.evening": "좋은 저녁입니다",
      "today.greet.night": "편안한 밤입니다",
      "today.remaining": "오늘 남은 카드 {n}장",
      "today.one": "오늘 남은 카드 {n}장",
      "today.none": "오늘 할 카드를 모두 마쳤습니다",
      "decks.empty.title": "아직 덱이 없습니다",
      "decks.empty.body": "Anki 패키지, CSV 파일, 폴더를 가져와서 시작하세요.",
      "decks.empty.formats": "가져올 수 있는 형식",
      "decks.empty.action": "덱 가져오기",
      "study.back": "덱 목록",
      "study.show": "정답 보기",
      "study.again": "다시",
      "study.hard": "어려움",
      "study.good": "알맞음",
      "study.easy": "쉬움",
      "study.hint.space": "정답 보기 / 알맞음",
      "study.hint.rate": "평가",
      "study.hint.back": "덱 목록",
      "study.frame": "카드",
      "study.rate": "{name}, 다음은 {when} 뒤",
      "done.title": "수고했습니다!",
      "done.body": "이 덱은 지금 할 공부를 모두 마쳤습니다.",
      "done.studied": "이번에 카드 {n}장을 공부했습니다.",
      "done.next": "다음 카드는 {when} 뒤에 나옵니다.",
      "done.back": "덱 목록으로",
      "done.again": "남은 카드 확인",
      "import.title": "가져오기",
      "import.intro": "파일을 고르세요. 형식은 자동으로 알아냅니다.",
      "import.choose": "파일 선택",
      "import.drop": "또는 파일을 여기로 끌어 놓으세요",
      "import.pathEmpty": "경로를 먼저 입력하세요.",
      "import.formats": "지원: Anki 패키지(.apkg), CSV/TSV 텍스트, JSON, 로컬 덱 폴더.",
      "import.pathSummary": "경로로 폴더나 파일 가져오기",
      "import.pathLabel": "이 컴퓨터의 경로",
      "import.pathButton": "가져오기",
      "import.working": "가져오는 중...",
      "import.tooBig": "파일이 {max} MiB보다 큽니다.",
      "import.sum.added": "노트 {n}개를 추가했습니다.",
      "import.sum.added1": "노트 1개를 추가했습니다.",
      "import.sum.none": "새로 추가한 노트가 없습니다.",
      "import.study": "학습하기",
      "import.format": "형식",
      "import.decks": "덱",
      "import.added": "추가한 노트",
      "import.skipped": "건너뛴 노트",
      "import.updated": "갱신한 노트",
      "import.media": "추가한 미디어 파일",
      "import.warnings": "경고 ({n})",
      "import.another": "다른 파일 가져오기",
      "import.failed": "가져오기에 실패했습니다.",
      "import.code": "원인 코드: {code}",
      "fmt.apkg-v11": "Anki 패키지(.apkg, 이전 형식)",
      "fmt.apkg-v18": "Anki 패키지(.apkg)",
      "fmt.csv": "CSV 텍스트",
      "fmt.tsv": "TSV 텍스트",
      "fmt.text": "Anki 텍스트 파일",
      "fmt.json": "JSON",
      "fmt.folder": "덱 폴더",
      "settings.title": "설정",
      "settings.language": "언어",
      "settings.theme": "화면 테마",
      "settings.languageHint": "앱에 쓰는 언어입니다.",
      "settings.themeHint": "밝게, 어둡게, 또는 시스템 설정을 따릅니다.",
      "settings.auto": "자동",
      "settings.light": "밝게",
      "settings.dark": "어둡게",
      "err.title": "문제가 생겼습니다",
      "err.screen.generic": "예상하지 못한 오류가 났습니다. 잠시 뒤에 다시 시도해 주세요.",
      "err.generic": "문제가 생겼습니다. 다시 시도해 주세요.",
      "err.stale": "카드가 바뀌었습니다. 지금 카드를 보여 드립니다.",
      "err.network": "앱에 연결할 수 없습니다. 앱이 아직 실행 중인가요?",
      "err.backend_unavailable": "아직 열린 컬렉션이 없습니다. --demo 로 시작하면 학습 화면을 써 볼 수 있습니다.",
      "err.import_failed": "파일을 읽지 못했습니다."
    }
  };

  var current = "en";

  function detect(choice) {
    if (choice === "en" || choice === "ko") { return choice; }
    var languages = navigator.languages && navigator.languages.length
      ? navigator.languages : [navigator.language || "en"];
    return String(languages[0]).toLowerCase().indexOf("ko") === 0 ? "ko" : "en";
  }

  function t(key, vars) {
    var text = messages[current][key];
    if (text === undefined) { text = messages.en[key]; }
    if (text === undefined) { return key; }
    if (vars) {
      text = text.replace(/\{(\w+)\}/g, function (whole, name) {
        return vars[name] === undefined ? whole : String(vars[name]);
      });
    }
    return text;
  }

  function has(key) {
    return messages.en[key] !== undefined;
  }

  function setLanguage(choice) {
    current = detect(choice);
    document.documentElement.lang = current;
    return current;
  }

  window.srI18n = { t: t, has: has, setLanguage: setLanguage, language: function () { return current; } };
})();
