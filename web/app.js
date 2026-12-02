const form = document.querySelector("#import-form");
const input = document.querySelector("#zip");
const demoForm = document.querySelector("#demo-form");
const demoSelect = document.querySelector("#demo-select");
const status = document.querySelector("#status");
const project = document.querySelector("#project");
const projectName = document.querySelector("#project-name");
const files = document.querySelector("#files");
const token = document.querySelector('meta[name="session-token"]').content;
const controls = document.querySelectorAll("#project-loading input, #project-loading select, #project-loading button");
const analysis = document.querySelector("#analysis");
const projectControls = document.querySelector("#project-controls");
const trusted = document.querySelector("#trusted");
const analyzeButton = document.querySelector("#analyze");
const analysisStatus = document.querySelector("#analysis-status");
const functions = document.querySelector("#functions");
const functionList = document.querySelector("#function-list");
const modePicker = document.querySelector("#mode-picker");
const testMode = document.querySelector("#test-mode");
const contract = document.querySelector("#contract");
const functionSelect = document.querySelector("#function");
const scalarCases = document.querySelector("#scalar-cases");
const addCase = document.querySelector("#add-case");
const suiteFile = document.querySelector("#suite-file");
const suiteStatus = document.querySelector("#suite-status");
const maxCases = 10;
const textEncoder = new TextEncoder();
const programSection = document.querySelector("#program-section");
const programForm = document.querySelector("#program-form");
const programTests = document.querySelector("#program-tests");
const addProgramTest = document.querySelector("#add-program-test");
const importProgramSuite = document.querySelector("#import-program-suite");
const programSuiteStatus = document.querySelector("#program-suite-status");
const programConfirmed = document.querySelector("#program-confirmed");
const maxProgramJson = 1024 * 1024;
const maxProgramText = 8192;
const report = document.querySelector("#report");
const analysisDiagnostics = document.querySelector("#analysis-diagnostics");
const runDiagnostics = document.querySelector("#run-diagnostics");
const vectors = document.querySelector("#vectors");
const vectorForm = document.querySelector("#vector-form");
const profileSelect = document.querySelector("#vector-profile");
const mappingBox = document.querySelector("#vector-mapping");
const vectorCapacity = document.querySelector("#vector-capacity");
const vectorConfirmed = document.querySelector("#vector-confirmed");
const vectorChecks = document.querySelector("#vector-checks");
const capacity = document.querySelector("#capacity");
const full = document.querySelector("#full");
const successFields = ["push", "get", "pop"].map(operation => document.querySelector(`#${operation}-success`));
const operationLabels = {
  create: "Создание", push: "Добавление", pop: "Удаление",
  size: "Размер", get: "Получение элемента", destroy: "Освобождение",
};
const profileLabels = { dynamic: "Динамический", static: "Статический" };
const modeLabels = { scalar: "Функции", vector: "Вектор", program: "Программа целиком" };
const comparisonLabels = { strict: "Строгое", lines: "Построчное", tokens: "По токенам" };
const modeSections = { scalar: contract, vector: vectors, program: programSection };
const reportLabels = {
  pass: "Тест пройден.",
  batch_failed: "В наборе есть непройденные проверки.",
  mismatch: "Результат отличается от ожидаемого.",
  build_error: "Ошибка сборки. Тест не запущен.",
  build_timeout: "Истекло время сборки. Тест не запущен.",
  timeout: "Истекло время выполнения теста.",
  runtime_error: "Ошибка выполнения тестовой программы.",
  not_completed: "Проверка не завершена.",
};
let projectId;
let projectTexts = [];
let foundFunctions = [];
let vectorProfiles = [];

function setBusy(busy) {
  controls.forEach(control => { control.disabled = busy; });
  projectControls.disabled = busy;
}

function feedback(element, message, state) {
  element.textContent = message;
  element.toggleAttribute("data-pending", state === "pending");
  element.classList.toggle("error", state === "error");
}

async function loadProject(endpoint, name, archive) {
  setBusy(true);
  feedback(status, "Загрузка проекта…", "pending");

  try {
    const headers = { "X-Session-Token": token };
    if (archive) {
      headers["Content-Type"] = "application/zip";
      headers["X-Project-Name"] = encodeURIComponent(name);
    }
    const response = await fetch(endpoint, { method: "POST", headers, body: archive });
    const result = await response.json();
    if (!response.ok) {
      feedback(status, result.error, "error");
      return;
    }

    const items = result.files.map(path => {
      const item = document.createElement("li");
      item.textContent = path;
      return item;
    });
    files.replaceChildren(...items);
    projectName.textContent = name;
    project.hidden = false;
    projectId = result.project;
    projectTexts = result.texts ?? [];
    document.querySelector("#program-demo-suite").hidden = endpoint !== "/api/demo-program";
    const staticDemo = endpoint === "/api/demo-static";
    if (!archive) {
      input.value = "";
    }
    trusted.checked = false;
    for (const field of successFields) {
      field.value = "0";
    }
    capacity.value = staticDemo ? "8" : "";
    full.value = staticDemo ? "-2" : "";
    resetAnalysis();
    feedback(analysisStatus, "");
    analysis.hidden = false;
    feedback(status, `Проект загружен. Файлов с исходниками: ${items.length}.`);
  } catch {
    feedback(status, "Не удалось получить ответ от локального приложения.", "error");
  } finally {
    setBusy(false);
  }
}

form.addEventListener("submit", event => {
  event.preventDefault();
  const archive = input.files[0];
  if (!archive) return;
  if (archive.size > 10 * 1024 * 1024) {
    feedback(status, "Размер ZIP превышает 10 МиБ.", "error");
    return;
  }
  loadProject("/api/import", archive.name, archive);
});

demoForm.addEventListener("submit", event => {
  event.preventDefault();
  loadProject(demoSelect.value, demoSelect.selectedOptions[0].textContent);
});

function showMode() {
  for (const [mode, section] of Object.entries(modeSections)) {
    section.hidden = testMode.value !== mode;
  }
}

testMode.addEventListener("change", showMode);

function resetAnalysis() {
  foundFunctions = [];
  vectorProfiles = [];
  functions.replaceChildren();
  functionList.hidden = true;
  functionList.open = false;
  modePicker.hidden = true;
  testMode.replaceChildren();
  showMode();
  functionSelect.replaceChildren();
  scalarCases.replaceChildren();
  programForm.hidden = true;
  programForm.reset();
  programTests.replaceChildren();
  feedback(programSuiteStatus, "");
  feedback(suiteStatus, "");
  analysisDiagnostics.hidden = true;
  analysisDiagnostics.open = false;
  runDiagnostics.hidden = true;
  report.hidden = true;
  vectorConfirmed.checked = false;
  profileSelect.replaceChildren();
  mappingBox.replaceChildren();
  vectorChecks.replaceChildren();
  vectorChecks.hidden = true;
  for (const selector of ["#analysis-output", "#result", "#build-output", "#run-output"]) {
    document.querySelector(selector).textContent = "";
  }
}

function showArguments() {
  scalarCases.replaceChildren();
  feedback(suiteStatus, "");
  appendCase();
}

function updateCaseControls() {
  const rows = Array.from(scalarCases.children);
  rows.forEach((row, index) => {
    row.querySelector("legend").textContent = `Проверка ${index + 1}`;
    row.querySelector("button").disabled = rows.length === 1;
  });
  addCase.disabled = rows.length >= maxCases;
}

function appendCase(test) {
  const { arity, parameter_types: types } = foundFunctions[functionSelect.value];
  const row = document.createElement("fieldset");
  row.className = "test-card";
  row.append(document.createElement("legend"));
  const fields = document.createElement("div");
  fields.className = "two-columns";
  const argumentsColumn = document.createElement("div");
  argumentsColumn.className = "stack";
  fields.append(argumentsColumn);
  if (!arity) {
    const hint = document.createElement("p");
    hint.className = "hint";
    hint.textContent = "Функция без аргументов";
    argumentsColumn.append(hint);
  }
  for (let index = 0; index <= arity; index++) {
    const label = document.createElement("label");
    label.className = "field";
    label.textContent = index === arity ? "Ожидаемый результат" : `Аргумент ${index + 1}`;
    const isString = types[index] === "const char *";
    const field = document.createElement(isString ? "textarea" : "input");
    if (isString) {
      label.textContent += " (строка)";
      field.rows = 2;
    } else {
      field.type = "number";
      field.min = "-2147483648";
      field.max = "2147483647";
      field.step = "1";
      field.required = true;
    }
    field.value = (index === arity ? test?.expected : test?.arguments[index]) ?? "";
    label.append(field);
    (index === arity ? fields : argumentsColumn).append(label);
  }
  const remove = document.createElement("button");
  remove.className = "danger";
  remove.type = "button";
  remove.textContent = "Удалить проверку";
  remove.addEventListener("click", () => {
    row.remove();
    updateCaseControls();
  });
  row.append(fields, remove);
  scalarCases.append(row);
  updateCaseControls();
}

function readCases() {
  return Array.from(scalarCases.children, row => {
    const values = Array.from(row.querySelectorAll("input, textarea"), field =>
      field.type === "number" ? field.valueAsNumber : field.value);
    const expected = values.pop();
    return { arguments: values, expected };
  });
}

function downloadJson(blob, filename) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function validInt(value) {
  return Number.isInteger(value) && value >= -2147483648 && value <= 2147483647;
}

function validText(value, limit) {
  return typeof value === "string" && !/[\uD800-\uDFFF]/u.test(value)
    && textEncoder.encode(value).length <= limit;
}

function validCases(cases, types) {
  return cases.every(test => Array.isArray(test?.arguments) && test.arguments.length === types.length
    && validInt(test.expected) && test.arguments.every((value, index) =>
      types[index] === "int" ? validInt(value) : validText(value, 4096) && !value.includes("\0")));
}

async function requestProject(endpoint, payload) {
  const response = await fetch(endpoint, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Session-Token": token },
    body: JSON.stringify({ ...payload, project: projectId, trusted: trusted.checked }),
  });
  const data = await response.json();
  return { response, data };
}

async function projectAction(endpoint, payload, message, render) {
  if (!trusted.checked) {
    feedback(analysisStatus, "Подтвердите, что доверяете исходникам проекта.", "error");
    return;
  }
  setBusy(true);
  report.hidden = true;
  feedback(analysisStatus, message, "pending");
  try {
    const { response, data } = await requestProject(endpoint, payload);
    if (response.ok) {
      feedback(analysisStatus, "");
      render(data);
    } else {
      feedback(analysisStatus, data.error, "error");
    }
  } catch {
    feedback(analysisStatus, "Не удалось получить ответ от локального приложения.", "error");
  } finally {
    setBusy(false);
  }
}

function formatDiagnostic(result) {
  const code = result.code === null ? "Лимит времени истёк." : `Код завершения: ${result.code}.`;
  return `${code}\n${result.output || "Вывод отсутствует."}`;
}

function showAnalysis(data) {
  foundFunctions = data.functions;
  const options = [];
  foundFunctions.forEach((item, index) => {
    const row = document.createElement("li");
    const signature = document.createElement("code");
    signature.textContent = item.signature;
    row.append(signature, item.reason ? ` — ${item.reason}` : " — доступна для теста.");
    const locations = document.createElement("ul");
    item.locations.forEach(location => {
      const entry = document.createElement("li");
      const kind = location.definition ? "определение" : "объявление";
      entry.textContent = `${location.path}:${location.line} (${kind}) — ${location.signature}`;
      locations.append(entry);
    });
    row.append(locations);
    functions.append(row);
    if (!item.reason) {
      const option = document.createElement("option");
      option.value = index;
      option.textContent = item.signature;
      options.push(option);
    }
  });
  let summary = `Анализ завершён. Найдено функций: ${foundFunctions.length}. Доступно для скалярных тестов: ${options.length}.`;
  if (data.excluded.length) {
    summary += ` Файлы с main: ${data.excluded.join(", ")}.`;
  }
  analysisDiagnostics.hidden = data.diagnostics.length === 0;
  document.querySelector("#analysis-output").textContent = data.diagnostics
    .map(item => `${item.unit}\n${formatDiagnostic(item)}`).join("\n\n");
  functionSelect.replaceChildren(...options);
  functionList.hidden = foundFunctions.length === 0;
  if (options.length) {
    showArguments();
  }
  programForm.hidden = !data.program_available;
  if (data.program_available) {
    appendProgramTest();
    document.querySelector("#program-status").textContent = `Точка входа: ${data.excluded[0]}.`;
  }
  showVectorProfiles(data.vectors);
  const available = { scalar: options.length, vector: data.vectors.length, program: data.program_available };
  const modes = Object.keys(available).filter(mode => available[mode]);
  testMode.replaceChildren(...modes.map(mode => new Option(modeLabels[mode], mode)));
  modePicker.hidden = modes.length < 2;
  showMode();
  feedback(analysisStatus, modes.length ? summary : summary + " Для проекта нет доступных режимов проверки.");
}

function showVectorProfiles(profiles) {
  vectorProfiles = profiles;
  profileSelect.replaceChildren(...profiles.map((profile, index) => {
    const option = document.createElement("option");
    option.value = index;
    option.textContent = `${profileLabels[profile.profile]} · ${profile.type} · ${profile.header}`;
    return option;
  }));
  if (profiles.length) {
    showMapping();
  }
}

function showMapping() {
  const profile = vectorProfiles[profileSelect.value];
  const isStatic = profile.profile === "static";
  vectorCapacity.hidden = !isStatic;
  for (const field of [capacity, full]) {
    field.disabled = !isStatic;
    field.required = isStatic;
  }
  vectorConfirmed.checked = false;
  mappingBox.replaceChildren();
  for (const [operation, choices] of Object.entries(profile.operations)) {
    const label = document.createElement("label");
    label.className = "field";
    label.textContent = `${operationLabels[operation]} `;
    const select = document.createElement("select");
    select.name = operation;
    select.required = true;
    const placeholder = document.createElement("option");
    placeholder.textContent = "Выберите функцию";
    placeholder.value = "";
    placeholder.disabled = true;
    placeholder.hidden = true;
    select.append(placeholder);
    for (const choice of choices) {
      const option = document.createElement("option");
      option.value = choice.function;
      option.textContent = foundFunctions[choice.function].signature;
      select.append(option);
    }
    const first = choices[0];
    if (first.score >= 2 && first.score > (choices[1]?.score ?? -1)) {
      select.value = first.function;
    } else {
      select.value = "";
    }
    label.append(select);
    mappingBox.append(label);
  }
}

function showVectorChecks(checks, count) {
  const stages = {
    empty: "Размер нового вектора равен нулю",
    first: "Размер вырос, первый элемент доступен",
    sequence: `Размер и порядок после ${count} добавлений`,
    full: "Код заполнения, размер и содержимое полного вектора",
    pop: "Удалённый элемент, уменьшение размера и сохранность остальных элементов",
    reinsert: "Повторное добавление и сохранность содержимого",
  };
  vectorChecks.replaceChildren(...checks.map(check => {
    const item = document.createElement("li");
    const label = stages[check.stage] ?? check.stage;
    item.textContent = check.passed ? `${label} — пройдено.`
      : `${label} — ${check.expression}. Ожидалось: ${check.expected}. Получено: ${check.actual}.`;
    return item;
  }));
  vectorChecks.hidden = checks.length === 0;
}

function showReport(data) {
  const isProgram = data.cases?.[0]?.stage === "program";
  const mode = isProgram ? "program" : Array.isArray(data.checks) ? "vector" : "scalar";
  const heading = document.querySelector("#report-title");
  heading.textContent = `Результат проверки · ${modeLabels[mode]}`;
  showOutcome("#result", data.status, data.counts);
  showScalarResults("#scalar-results", isProgram ? [] : data.runs ?? []);
  showVectorChecks(data.checks ?? [], data.count);
  renderProgramOutput("#program-result", isProgram ? data : null);
  runDiagnostics.querySelector("summary").textContent = isProgram ? "Диагностика программы (stderr)" : "Вывод тестовой программы";
  renderDiagnostics(data, "#build-output", runDiagnostics, "#run-output");
  report.hidden = false;
  heading.focus();
  if (data.history_error) {
    feedback(analysisStatus, data.history_error, "error");
  } else if (data.report_id && historyPanel.open) {
    loadHistory(data.report_id);
  }
}

analyzeButton.addEventListener("click", () => {
  if (trusted.checked) {
    resetAnalysis();
  }
  projectAction("/api/analyze", {}, "GCC анализирует исходники…", showAnalysis);
});
functionSelect.addEventListener("change", showArguments);
addCase.addEventListener("click", () => appendCase());
document.querySelector("#export-suite").addEventListener("click", () => {
  if (!contract.reportValidity()) return;
  const { name, arity, parameter_types: types } = foundFunctions[functionSelect.value];
  const cases = readCases();
  if (!validCases(cases, types)) {
    feedback(suiteStatus, "Проверьте целые числа и строки до 4096 байт UTF-8 без нулевого байта.", "error");
    return;
  }
  const func = types.includes("const char *") ? { name, arity, parameter_types: types } : { name, arity };
  const suite = { type: "c-test-helper-scalar-suite", version: 1, function: func, cases };
  const blob = new Blob([JSON.stringify(suite, null, 2)], { type: "application/json" });
  if (blob.size > 64 * 1024) {
    feedback(suiteStatus, "Размер файла набора превышает 64 КиБ.", "error");
    return;
  }
  downloadJson(blob, "test-suite.json");
  feedback(suiteStatus, "Набор JSON экспортирован.");
});
suiteFile.addEventListener("change", async () => {
  const file = suiteFile.files[0];
  suiteFile.value = "";
  if (!file) return;
  setBusy(true);
  feedback(suiteStatus, "Чтение набора…", "pending");
  try {
    if (file.size > 64 * 1024) throw new Error("Размер файла набора превышает 64 КиБ.");
    let suite;
    try {
      suite = JSON.parse(await file.text());
    } catch {
      throw new Error("Не удалось прочитать JSON набора.");
    }
    if (suite?.type !== "c-test-helper-scalar-suite" || suite.version !== 1
        || !Array.isArray(suite.cases) || suite.cases.length < 1 || suite.cases.length > maxCases) {
      throw new Error(`Ожидается JSON набора версии 1 с числом проверок от 1 до ${maxCases}.`);
    }
    const index = foundFunctions.findIndex(func => !func.reason
      && func.name === suite.function?.name && func.arity === suite.function?.arity
      && (suite.function.parameter_types === undefined
        ? func.parameter_types.every(type => type === "int")
        : JSON.stringify(func.parameter_types) === JSON.stringify(suite.function.parameter_types)));
    if (index === -1) throw new Error("В проекте нет доступной функции для этого набора.");
    if (!validCases(suite.cases, foundFunctions[index].parameter_types)) {
      throw new Error("Проверьте число и типы аргументов и ожидаемые результаты.");
    }
    functionSelect.value = String(index);
    scalarCases.replaceChildren();
    suite.cases.forEach(appendCase);
    feedback(suiteStatus, `Загружено проверок: ${suite.cases.length}.`);
  } catch (error) {
    feedback(suiteStatus, error.message, "error");
  } finally {
    setBusy(false);
  }
});
contract.addEventListener("submit", event => {
  event.preventDefault();
  projectAction("/api/check", {
    function: Number(functionSelect.value), cases: readCases(),
  }, "Сборка и выполнение набора…", showReport);
});

function updateProgramTestControls() {
  const rows = Array.from(programTests.children);
  rows.forEach((row, index) => {
    row.querySelector("legend").textContent = `Тест ${index + 1}`;
    row.querySelector(".remove-program-test").disabled = rows.length === 1;
  });
  addProgramTest.disabled = rows.length >= maxCases;
  programConfirmed.checked = false;
}

function appendProgramTest(test) {
  const row = document.querySelector("#program-test-template").content.firstElementChild.cloneNode(true);
  row.querySelector(".program-test-name").value = test?.name ?? `Тест ${programTests.children.length + 1}`;
  row.querySelector(".program-comparison").value = test?.comparison ?? "strict";
  for (const [field, title] of [["stdin", "Ввод (stdin)"], ["expected_stdout", "Ожидаемый вывод (stdout)"]]) {
    const source = document.querySelector("#program-source-template").content.firstElementChild.cloneNode(true);
    source.dataset.field = field;
    source.querySelector("legend").textContent = title;
    const select = source.querySelector(".program-source-kind");
    const text = source.querySelector("textarea");
    const path = source.querySelector(".program-source-path");
    const file = source.querySelector("input[type=file]");
    select.querySelector('[value="project"]').disabled = projectTexts.length === 0;
    for (const name of projectTexts) {
      const option = document.createElement("option");
      option.value = name;
      option.textContent = name;
      path.append(option);
    }
    const toggle = () => {
      for (const [mode, control] of [["inline", text], ["project", path], ["upload", file]]) {
        control.disabled = select.value !== mode;
        control.parentElement.hidden = control.disabled;
      }
    };
    if (test?.[field + "_file"] !== undefined) {
      select.value = "project";
      path.value = test[field + "_file"];
    } else {
      text.value = test?.[field] ?? "";
      if (test?.[field] !== undefined && text.value !== test[field]) {
        text.dataset.original = test[field];
        text.addEventListener("input", () => { delete text.dataset.original; }, { once: true });
      }
    }
    select.addEventListener("change", toggle);
    toggle();
    row.querySelector(".program-sources").append(source);
  }
  const dataFiles = row.querySelector(".program-data-files");
  dataFiles.hidden = projectTexts.length === 0;
  const selectedFiles = new Set(test?.data_files ?? []);
  const fileOptions = dataFiles.querySelector(".data-file-options");
  for (const path of projectTexts) {
    const label = document.createElement("label");
    label.className = "check";
    const file = document.createElement("input");
    file.type = "checkbox";
    file.value = path;
    file.checked = selectedFiles.has(path);
    label.append(file, path);
    fileOptions.append(label);
  }
  row.querySelector(".remove-program-test").addEventListener("click", () => {
    row.remove();
    updateProgramTestControls();
  });
  programTests.append(row);
  updateProgramTestControls();
}

async function collectProgramTests(forExport) {
  const tests = [];
  for (const row of programTests.children) {
    const test = {
      name: row.querySelector(".program-test-name").value,
      comparison: row.querySelector(".program-comparison").value,
    };
    for (const source of row.querySelectorAll(".program-source")) {
      const field = source.dataset.field;
      const mode = source.querySelector(".program-source-kind").value;
      if (mode === "project") {
        test[field + "_file"] = source.querySelector(".program-source-path").value;
      } else if (mode === "upload") {
        const file = source.querySelector("input[type=file]").files[0];
        if (!file || !file.name.toLowerCase().endsWith(".txt") || file.size > maxProgramText) {
          throw new Error(`Тест «${test.name}», ${field}. Выберите TXT до 8 КиБ.`);
        }
        try {
          test[field] = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
        } catch {
          throw new Error(`Тест «${test.name}», ${field}. Не удалось прочитать TXT в UTF-8.`);
        }
        if (!forExport) test[field + "_name"] = file.name;
      } else {
        const text = source.querySelector("textarea");
        test[field] = text.dataset.original ?? text.value;
      }
      if (field in test && !validText(test[field], maxProgramText)) {
        throw new Error(`Тест «${test.name}», ${field}. Допустим текст до 8 КиБ UTF-8.`);
      }
    }
    const dataFiles = Array.from(row.querySelectorAll(".data-file-options input"))
      .filter(file => file.checked).map(file => file.value);
    if (dataFiles.length) test.data_files = dataFiles;
    tests.push(test);
  }
  return tests;
}

async function programSuiteAction(message, action) {
  setBusy(true);
  feedback(programSuiteStatus, message, "pending");
  try {
    await action();
  } catch (error) {
    feedback(programSuiteStatus, error.message, "error");
  } finally {
    setBusy(false);
  }
}

async function checkProgramRequest(endpoint, payload) {
  let result;
  try {
    result = await requestProject(endpoint, payload);
  } catch {
    throw new Error("Не удалось получить ответ от локального приложения.");
  }
  if (!result.response.ok) throw new Error(result.data.error);
  return result.data;
}

addProgramTest.addEventListener("click", () => appendProgramTest());
programForm.addEventListener("input", event => {
  if (event.target !== programConfirmed) programConfirmed.checked = false;
});
programForm.addEventListener("change", event => {
  if (event.target !== programConfirmed) programConfirmed.checked = false;
});
importProgramSuite.addEventListener("change", () => {
  const file = importProgramSuite.files[0];
  importProgramSuite.value = "";
  if (!file) return;
  return programSuiteAction("Чтение и проверка набора…", async () => {
    if (file.size > maxProgramJson) throw new Error("Размер набора превышает 1 МиБ.");
    let suite;
    try {
      suite = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer()));
    } catch {
      throw new Error("Не удалось прочитать JSON в UTF-8.");
    }
    if (!Array.isArray(suite?.tests) || Object.keys(suite).length !== 1) {
      throw new Error("Ожидается набор программы с массивом tests.");
    }
    const data = await checkProgramRequest("/api/program-suite", suite);
    programTests.replaceChildren();
    suite.tests.forEach(appendProgramTest);
    feedback(programSuiteStatus, `Загружено тестов: ${data.count}.`);
  });
});
document.querySelector("#export-program-suite").addEventListener("click", () => programSuiteAction("Подготовка файла JSON…", async () => {
  const tests = await collectProgramTests(true);
  const blob = new Blob([JSON.stringify({ tests }, null, 2)], { type: "application/json" });
  if (blob.size > maxProgramJson) throw new Error("Размер набора превышает 1 МиБ.");
  await checkProgramRequest("/api/program-suite", { tests });
  downloadJson(blob, "program-tests.json");
  feedback(programSuiteStatus, "Набор JSON экспортирован.");
}));
programForm.addEventListener("submit", event => {
  event.preventDefault();
  if (!programConfirmed.checked) return;
  programConfirmed.checked = false;
  return programSuiteAction("Чтение данных тестов…", async () => {
    const tests = await collectProgramTests(false);
    feedback(programSuiteStatus, "Сборка и выполнение набора программы…", "pending");
    report.hidden = true;
    const data = await checkProgramRequest("/api/program-check", { tests, confirmed: true });
    feedback(programSuiteStatus, "");
    showReport(data);
  });
});

profileSelect.addEventListener("change", showMapping);
vectorForm.addEventListener("input", event => {
  if (event.target !== vectorConfirmed) {
    vectorConfirmed.checked = false;
  }
});
vectorForm.addEventListener("submit", event => {
  event.preventDefault();
  const mapping = Object.fromEntries(Array.from(mappingBox.querySelectorAll("select"),
    select => [select.name, select.value === "" ? null : Number(select.value)]));
  projectAction("/api/vector-check", {
    vector: Number(profileSelect.value), mapping, confirmed: vectorConfirmed.checked,
    push_success: successFields[0].valueAsNumber, get_success: successFields[1].valueAsNumber,
    pop_success: successFields[2].valueAsNumber, capacity: capacity.valueAsNumber, full: full.valueAsNumber,
  }, "Сборка и выполнение теста вектора…", showReport);
});

const historyPanel = document.querySelector("#history");
const historyStatus = document.querySelector("#history-status");
const historySelect = document.querySelector("#history-report");
const historyDownload = document.querySelector("#history-download");
const historyDetail = document.querySelector("#history-detail");
let historyRequest = 0;

async function getHistory(path) {
  const response = await fetch(path, { headers: { "X-Session-Token": token } });
  if (!response.ok) {
    throw new Error((await response.json()).error);
  }
  return response;
}

function reportDate(value) {
  return new Date(value).toLocaleString("ru-RU");
}

async function loadHistory(selectedId) {
  const request = ++historyRequest;
  feedback(historyStatus, "Загрузка истории…", "pending");
  try {
    const { reports } = await (await getHistory("/api/history")).json();
    if (request !== historyRequest) return;
    const selected = selectedId ?? historySelect.value;
    const options = reports.map(item => {
      const option = document.createElement("option");
      option.value = item.id;
      const kind = { vector: "Вектор", scalar: "Скалярная функция", program: "Программа" }[item.kind];
      option.textContent = `${item.project} · ${reportDate(item.started_at)} · ${kind} · ${reportLabels[item.status]}`;
      return option;
    });
    historySelect.replaceChildren(...options);
    document.querySelector("#history-controls").hidden = options.length === 0;
    if (options.length) {
      historySelect.value = reports.some(item => item.id === selected) ? selected : reports[0].id;
      await openHistoryReport();
    } else {
      historyDetail.hidden = true;
      historyDownload.disabled = true;
      feedback(historyStatus, "Сохранённых отчётов пока нет.");
    }
  } catch (error) {
    if (request === historyRequest) feedback(historyStatus, error.message, "error");
  }
}

function replaceHistoryItems(selector, values) {
  document.querySelector(selector).replaceChildren(...values.map(value => {
    const item = document.createElement("li");
    item.textContent = value;
    return item;
  }));
}

function formatHistoryValue(value) {
  const fields = { size: "размер", element: "элемент", first: "первый элемент", last: "последний элемент",
    return_code: "код возврата", removed: "удалённый элемент" };
  if (value !== null && typeof value === "object") {
    return Object.entries(value).map(([key, number]) => `${fields[key]} ${number}`).join(", ");
  }
  return value ?? "—";
}

function reportSummary(status, counts) {
  const { passed, not_passed: failed, not_completed: unfinished } = counts;
  return `${reportLabels[status]} Всего: ${counts.total ?? (passed + failed)}. Успешно: ${passed}. Не пройдено: ${failed}. Из них не завершено: ${unfinished}.`;
}

function showOutcome(selector, status, counts) {
  const summary = document.querySelector(selector);
  summary.textContent = reportSummary(status, counts);
  summary.dataset.status = status;
}

function scalarResult(test, args) {
  return `Аргументы (${args.map(value => JSON.stringify(value)).join(", ")}). ${reportLabels[test.status]} Ожидалось: ${test.expected}. Получено: ${test.actual ?? "—"}.`;
}

function programSource(source) {
  if (source?.kind === "project") return `TXT из проекта · ${source.path}`;
  if (source?.kind === "upload") return `Отдельный TXT · ${source.path}`;
  return "Текст";
}

function renderComparedText(output, value, span) {
  if (!span) {
    output.textContent = value === null ? "Вывод недоступен." : value || "Пустой текст.";
    return;
  }
  const chars = Array.from(value);
  const [start, end] = span;
  const mark = document.createElement("mark");
  mark.className = "stdout-difference";
  mark.textContent = chars.slice(start, end).join("");
  if (!mark.textContent || /^[\r\n]+$/.test(mark.textContent)) mark.classList.add("difference-position");
  output.append(chars.slice(0, start).join(""), mark, chars.slice(end).join(""));
}

function renderProgramOutput(selector, result, programContract) {
  const container = document.querySelector(selector);
  container.replaceChildren();
  container.hidden = !result;
  if (!result) return;
  for (const test of result.runs ?? [result]) {
    const section = document.createElement("section");
    section.className = "program-result-test stack";
    const heading = document.createElement("h4");
    heading.textContent = test.name ?? "Тест программы";
    const state = document.createElement("p");
    state.textContent = reportLabels[test.status];
    const comparison = document.createElement("p");
    comparison.className = "hint";
    comparison.textContent = `Сравнение stdout · ${comparisonLabels[test.comparison ?? "strict"]}`;
    section.append(heading, state, comparison);
    if (test.difference) {
      const hint = document.createElement("p");
      hint.className = "hint";
      hint.textContent = "Выделено первое отличие. Вертикальная отметка показывает перенос или отсутствующий фрагмент.";
      section.append(hint);
    }
    if (test.data_files?.length) {
      const title = document.createElement("h5");
      title.textContent = "Файлы данных программы";
      const list = document.createElement("ul");
      for (const path of test.data_files) {
        const item = document.createElement("li");
        item.textContent = path;
        list.append(item);
      }
      section.append(title, list);
    }
    const grid = document.createElement("div");
    grid.className = "program-result-grid two-columns";
    const fields = [
      ["Ввод (stdin)", test.stdin ?? programContract?.stdin, test.stdin_source],
      ["Ожидаемый вывод (stdout)", test.expected, test.expected_source, null, test.difference?.expected],
      ["Фактический вывод (stdout)", test.actual, null, "actual-output", test.difference?.actual],
    ];
    for (const [label, value, source, position, span] of fields) {
      if (value === undefined) continue;
      const item = document.createElement("div");
      item.className = position ? `field ${position}` : "field";
      const caption = document.createElement("h5");
      caption.textContent = source ? `${label} · ${programSource(source)}` : label;
      const output = document.createElement("pre");
      renderComparedText(output, value, span);
      item.append(caption, output);
      grid.append(item);
    }
    section.append(grid);
    if (test.output_truncated) {
      const note = document.createElement("p");
      note.textContent = "Фактический вывод усечён.";
      section.append(note);
    }
    container.append(section);
  }
}

function showScalarResults(selector, runs) {
  replaceHistoryItems(selector, runs.map((run, index) => `Проверка ${index + 1}. ${scalarResult(run, run.arguments)}`));
  document.querySelector(selector).hidden = runs.length === 0;
}

function renderDiagnostics(result, buildSelector, runSection, runSelector) {
  const runs = result.runs ?? [result];
  const output = key => runs.map((run, index) => {
    if (!run[key]) return "";
    const prefix = result.runs ? `${run.name ?? `Проверка ${index + 1}`}\n` : "";
    return prefix + formatDiagnostic(run[key]);
  }).filter(Boolean).join("\n\n");
  const buildOutput = document.querySelector(buildSelector);
  buildOutput.textContent = result.build ? formatDiagnostic(result.build) : output("build");
  buildOutput.parentElement.open = false;
  const runOutput = output("run");
  runSection.open = false;
  runSection.hidden = !runOutput;
  document.querySelector(runSelector).textContent = runOutput;
}

function renderHistoryReport(saved) {
  document.querySelector("#history-project").textContent =
    `${saved.project.name} · ${reportDate(saved.started_at)}`;
  showOutcome("#history-counts", saved.result.status, saved.counts);
  const isProgram = saved.kind === "program";
  renderProgramOutput("#history-program", isProgram ? saved.result : null, saved.contract);
  document.querySelector("#history-function-results").hidden = isProgram;
  replaceHistoryItems("#history-functions", saved.functions.map(func => func.operation
    ? `${operationLabels[func.operation]} · ${func.signature}` : func.signature));
  const stageNames = {
    empty: "Новый вектор", first: "Первое добавление", sequence: "Серия добавлений",
    full: "Добавление в полный вектор", pop: "Удаление", reinsert: "Повторное добавление",
  };
  replaceHistoryItems("#history-cases", (isProgram ? [] : saved.cases).map(test => {
    if (test.stage === "scalar") return scalarResult(test, test.arguments ?? saved.contract.arguments);
    const description = test.expression ? `${stageNames[test.stage]} · ${test.expression}` : stageNames[test.stage];
    return `${description}. ${reportLabels[test.status]} Ожидалось: ${formatHistoryValue(test.expected)}. Получено: ${formatHistoryValue(test.actual)}.`;
  }));
  const runSection = document.querySelector("#history-run");
  runSection.querySelector("summary").textContent = isProgram ? "Диагностика программы (stderr)" : "Вывод тестовой программы";
  renderDiagnostics(saved.result, "#history-build", runSection, "#history-run-output");
}

async function openHistoryReport() {
  const request = ++historyRequest;
  const id = historySelect.value;
  feedback(historyStatus, "Загрузка отчёта…", "pending");
  historyDownload.disabled = true;
  historyDetail.hidden = true;
  try {
    const saved = await (await getHistory(`/api/history/${id}`)).json();
    if (request !== historyRequest) return;
    renderHistoryReport(saved);
    historyDetail.hidden = false;
    historyDownload.disabled = false;
    feedback(historyStatus, "");
  } catch (error) {
    if (request === historyRequest) feedback(historyStatus, error.message, "error");
  }
}

historyPanel.addEventListener("toggle", () => {
  if (historyPanel.open) loadHistory();
});
historySelect.addEventListener("change", openHistoryReport);
historyDownload.addEventListener("click", async () => {
  const id = historySelect.value;
  try {
    const response = await getHistory(`/api/history/${id}/download`);
    downloadJson(await response.blob(), `${id}.json`);
  } catch (error) {
    feedback(historyStatus, error.message, "error");
  }
});
