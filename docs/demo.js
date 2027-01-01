// SPDX-License-Identifier: MPL-2.0
"use strict";
const translations = {
  en: {
    empty: "Your first backup will appear here.",
    demo: "Interactive demo",
    reset: "Restart",
    language: "Language",
    history: "Version history",
    watch: "Watch video",
    windows: "Get LIMIT for Windows",
    safe: "Sample data in this tab only. No access to your files, encryption or changes to Windows.",
    titles: [
      "Recover a file.",
      "Save a revision.",
      "Try an overwrite.",
      "Find the right copy.",
      "Copy restored.",
    ],
    intro: [
      "A launch brief changes twice. Can you get the approved version back? Start with Smart protection on the sample folder.",
      "The first draft is backed up. Move the launch to Friday and save the approved brief.",
      "You have two saved versions. Simulate an accidental edit that replaces the working file with an empty note.",
      "The working file has lost its contents. Compare the saved versions and choose the approved brief.",
      "Compare the recovered copy with the working file. You can still restore a different version.",
    ],
    actions: [
      "Enable Smart protection",
      "Save approved brief",
      "Simulate overwrite",
      "Restore a separate copy",
      "Start again",
    ],
    hints: [
      "Smart protection keeps editing available and turns on automatic backups.",
      "Saving the revision keeps the first draft in the version history.",
      "Only the working file changes. This exercise skips the wait between backups.",
      "Preview a saved version before restoring. The working file stays untouched.",
      "The restored text is readable in a separate folder. Keep real restored files in a private location.",
    ],
    states: ["Ready", "Smart protection", "2 backups", "File overwritten", "Copy restored"],
    names: ["Draft", "Approved", "Overwritten"],
    subject: ["Launch brief", "Launch brief", "Empty note"],
    lines: [
      "Wednesday · Date to confirm",
      "Friday · Approved by the team",
      "No launch details left in this file.",
    ],
    current: "Working file",
    saved: "Backup",
    restored: "Restored copy",
    pending: "Not saved",
    back: "View restored copy",
    draft:
      "This draft still says Wednesday. You can restore it or choose the approved version at 10:15.",
    choose: "Choose a previous version",
    correct:
      "This is the approved brief. Restore it to a separate folder and leave the working file unchanged.",
    wrong:
      "Draft restored. The approved brief is still available at 10:15. Select it to restore another copy.",
    success: "Friday is back in the restored copy. The overwritten file still sits in Projects.",
  },
  ru: {
    empty: "Здесь появится первая копия.",
    demo: "Интерактивное демо",
    reset: "Начать заново",
    language: "Язык",
    history: "История версий",
    watch: "Смотреть видео",
    windows: "Скачать LIMIT для Windows",
    safe: "Учебные данные только в этой вкладке. Демо не читает ваши файлы, не шифрует их и не меняет настройки Windows.",
    titles: ["Верните файл.", "Сохраните правку.", "Измените файл.", "Найдите копию.", "Копия готова."],
    intro: [
      "План запуска изменится дважды. Сможете вернуть согласованную версию? Включите умную защиту учебной папки.",
      "Черновик уже сохранён. Перенесите запуск на пятницу и сохраните согласованный план.",
      "У вас две копии. Посмотрите, что произойдёт, если случайно заменить рабочий файл пустой заметкой.",
      "Рабочий файл пуст. Сравните копии и выберите согласованный вариант плана.",
      "Сравните восстановленный план с рабочим файлом. Можно вернуть и другую версию.",
    ],
    actions: [
      "Включить умную защиту",
      "Сохранить согласованный план",
      "Заменить файл пустой заметкой",
      "Восстановить в отдельную папку",
      "Пройти ещё раз",
    ],
    hints: [
      "Умная защита разрешает редактировать файлы и автоматически сохраняет копии.",
      "После сохранения новой версии черновик останется в истории.",
      "Изменится только рабочий файл. В демо пропущено ожидание между копированиями.",
      "Посмотрите, что в копиях. При восстановлении рабочий файл останется на месте.",
      "Текст в отдельной папке доступен без шифрования. Для реальных документов выберите защищённое место.",
    ],
    states: ["Можно начать", "Умная защита", "Две копии", "Файл заменён", "Копия готова"],
    names: ["Черновик", "Согласовано", "Замена"],
    subject: ["План запуска", "План запуска", "Пустая заметка"],
    lines: [
      "Среда · Дата уточняется",
      "Пятница · Команда подтвердила дату",
      "В файле больше нет плана запуска.",
    ],
    current: "Рабочий файл",
    saved: "Копия",
    restored: "Восстановлено",
    pending: "Нет копии",
    back: "К восстановленной копии",
    draft: "В черновике указана среда. Можно вернуть его или выбрать согласованный план за 10:15.",
    choose: "Выбрать предыдущую версию",
    correct: "Дата согласована. Восстановите план в отдельную папку, сохранив рабочий файл.",
    wrong: "Вернули черновик. Выберите версию за 10:15, чтобы восстановить и согласованный план.",
    success: "В копии снова указана пятница. В папке Projects остался изменённый рабочий файл.",
  },
  hy: {
    empty: "Այստեղ կհայտնվի առաջին պատճենը։",
    demo: "Ինտերակտիվ ցուցադրում",
    reset: "Սկսել նորից",
    language: "Լեզու",
    history: "Տարբերակների պատմություն",
    watch: "Դիտել տեսանյութը",
    windows: "Ներբեռնել LIMIT-ը Windows-ի համար",
    safe: "Օրինակը գործում է միայն այս ներդիրում։ Այն չի կարդում կամ գաղտնագրում ձեր ֆայլերը և չի փոխում Windows-ի կարգավորումները։",
    titles: [
      "Վերադարձեք ֆայլը։",
      "Պահեք փոփոխությունը։",
      "Փոխարինեք ֆայլը։",
      "Ընտրեք պատճենը։",
      "Պատճենը պատրաստ է։",
    ],
    intro: [
      "Գործարկման ծրագիրը երկու անգամ կփոխվի։ Կկարողանա՞ք գտնել հաստատված տարբերակը։ Միացրեք ուսումնական պանակի խելացի պաշտպանությունը։",
      "Սևագիրն արդեն պահված է։ Գործարկումը տեղափոխեք ուրբաթ և պահեք հաստատված ծրագիրը։",
      "Երկու տարբերակ ունեք։ Տեսեք՝ ինչ կլինի, եթե պատահաբար աշխատանքային ֆայլը փոխարինեք դատարկ գրառմամբ։",
      "Աշխատանքային ֆայլը դատարկ է։ Համեմատեք պատճենները և ընտրեք հաստատված տարբերակը։",
      "Համեմատեք վերականգնված պատճենն ու աշխատանքային ֆայլը։ Կարող եք վերականգնել նաև մեկ այլ տարբերակ։",
    ],
    actions: [
      "Միացնել խելացի պաշտպանությունը",
      "Պահել հաստատված ծրագիրը",
      "Փոխարինել դատարկ գրառմամբ",
      "Վերականգնել առանձին պանակում",
      "Սկսել նորից",
    ],
    hints: [
      "Խելացի պաշտպանությունը թույլ է տալիս խմբագրել ֆայլերը և ինքնաշխատ պահում է պատճենները։",
      "Նոր տարբերակը պահելուց հետո սևագիրը կմնա պատմության մեջ։",
      "Փոխվում է միայն աշխատանքային ֆայլը։ Այստեղ պատճենների ստեղծման միջև սպասելու կարիք չկա։",
      "Դիտեք պահված տարբերակները։ Վերականգնելիս աշխատանքային ֆայլը կմնա անփոփոխ։",
      "Առանձին պանակում տեքստը գաղտնագրված չէ։ Իրական փաստաթղթերը պահեք ապահով վայրում։",
    ],
    states: [
      "Պատրաստ է",
      "Խելացի պաշտպանություն",
      "Երկու պատճեն",
      "Ֆայլը փոխարինվեց",
      "Պատճենը պատրաստ է",
    ],
    names: ["Սևագիր", "Հաստատված", "Փոխարինված"],
    subject: ["Գործարկման ծրագիր", "Գործարկման ծրագիր", "Դատարկ գրառում"],
    lines: [
      "Չորեքշաբթի · Ամսաթիվը ճշտվում է",
      "Ուրբաթ · Թիմը հաստատել է օրը",
      "Ֆայլում այլևս ծրագրի մասին տեղեկություններ չկան։",
    ],
    current: "Աշխատանքային ֆայլ",
    saved: "Պահուստային պատճեն",
    restored: "Վերականգնված",
    pending: "Դեռ չկա",
    back: "Դիտել վերականգնվածը",
    draft: "Սևագրում նշված է չորեքշաբթի։ Կարող եք վերադարձնել այն կամ ընտրել 10:15-ի հաստատված ծրագիրը։",
    choose: "Ընտրել նախորդ տարբերակը",
    correct:
      "Ծրագիրը հաստատված է։ Վերականգնեք պատճենը առանձին պանակում՝ առանց աշխատանքային ֆայլը փոխելու։",
    wrong: "Սևագիրը վերականգնվեց։ Ընտրեք 10:15-ի տարբերակը՝ հաստատված ծրագիրը ևս վերականգնելու համար։",
    success: "Պատճենում կրկին նշված է ուրբաթ։ Փոփոխված ֆայլը մնացել է Projects պանակում։",
  },
};
const byId = (id) => document.getElementById(id);
const choices = Array.from(document.querySelectorAll("[data-version]"));
const languages = byId("lang");
const preferences = [
  new URLSearchParams(location.search).get("lang"),
  ...navigator.languages.map((l) => l.split("-")[0]),
];
languages.value = preferences.find((l) => Object.hasOwn(translations, l)) || "en";

let step = 0;
let selected = 0;
let restored = null;
const times = ["09:00", "10:15", "10:21"];

function render() {
  const t = translations[languages.value];
  document.documentElement.lang = languages.value;
  document.body.dataset.step = step;
  document.title = "LIMIT · " + t.demo + " | Olympus";
  languages.setAttribute("aria-label", t.language);
  byId("reset").title = t.reset;
  byId("versions").setAttribute("aria-label", t.history);
  document.querySelectorAll("[data-t]").forEach((el) => (el.textContent = t[el.dataset.t]));
  const working = Math.max(0, Math.min(step - 1, 2));
  const isCopy = selected === restored;
  const overwritten = selected === 2;
  const fields = {
    title: t.titles[step],
    explain: t.intro[step],
    status: t.states[step],
    state: isCopy ? t.restored : selected === working ? t.current : t.saved,
    time: times[selected],
    path: isCopy
      ? "Restored/" + times[selected].replace(":", "")
      : selected === working
        ? "Projects/"
        : "Backups/",
    subject: t.subject[selected],
    content: t.lines[selected],
    count: String(Math.min(step + 1, 4)).padStart(2, "0") + " / 04",
  };
  for (const [id, value] of Object.entries(fields)) byId(id).textContent = value;
  byId("paper").dataset.tone = overwritten ? "warning" : "normal";
  document.querySelectorAll(".progress i").forEach((el, i) => el.classList.toggle("on", i <= step));
  byId("empty").hidden = step !== 0;
  byId("versions").hidden = step === 0;
  choices.forEach((button, i) => {
    const available = step > i;
    button.disabled = !available;
    button.setAttribute("aria-pressed", String(available && i === selected));
    button.querySelector("b").textContent = available ? times[i] : "—";
    button.querySelector("span").textContent = available ? t.names[i] : t.pending;
  });
  let hint = t.hints[step],
    action = t.actions[step];
  if (step >= 3) {
    if (overwritten) {
      action = restored === null ? t.choose : t.back;
    } else if (isCopy) {
      hint = (selected === 0 ? t.wrong : t.success) + " " + t.hints[4];
      action = selected === 0 ? t.choose : t.actions[4];
    } else {
      hint = selected === 0 ? t.draft : t.correct;
      action = t.actions[3];
    }
  }
  byId("hint").textContent = hint;
  byId("next").querySelector("span").textContent = action;
}

function restart() {
  step = 0;
  selected = 0;
  restored = null;
  render();
}
byId("reset").addEventListener("click", restart);
languages.addEventListener("change", render);
choices.forEach((button, i) =>
  button.addEventListener("click", () => {
    selected = i;
    render();
  }),
);
byId("next").addEventListener("click", () => {
  if (step < 3) {
    step++;
    selected = step - 1;
  } else if (selected === 2) {
    selected = restored ?? 1;
  } else if (selected === restored) {
    if (selected === 1) return restart();
    selected = 1;
  } else {
    restored = selected;
    step = 4;
  }
  render();
});
render();
