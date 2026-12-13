<script setup lang="ts">
import { computed, ref, watch, onMounted, onBeforeUnmount } from "vue";
import {
  ArrowRightLeft,
  History,
  Upload,
  Download,
  Send,
  CalendarDays,
  ChevronDown,
} from "lucide-vue-next";
import { api, uploadFile } from "../../api";
import {
  admin,
  navigate,
  state,
  fail,
  notify,
  selectMonth,
  codeLabels,
  codeText,
  dateText,
} from "../../state";
import type {
  Board,
  Index,
  Channel,
  Person,
  PickedCell,
  Preview,
  Checks,
} from "../../types";
import ScheduleGrid from "../ScheduleGrid.vue";
import MonthPicker from "../MonthPicker.vue";
import Modal from "../Modal.vue";
import ShiftLegend from "../ShiftLegend.vue";
import ChangeList from "./ChangeList.vue";
import ReviewDialog from "./ReviewDialog.vue";
import { cellKey as key, registrationCells } from "./registrations";
import HistoryDialog from "./HistoryDialog.vue";
import WindowsDialog from "./WindowsDialog.vue";
import RegistrationDialog from "./RegistrationDialog.vue";
const props = defineProps<{ channel: Channel }>();
const showLegend = ref(false);
const proposed = props.channel === "proposed";
const board = ref<Board>(),
  index = ref<Index>();
const mode = ref<"swap" | "edit" | "register" | null>(null);
const dialog = ref<
  | "history"
  | "windows"
  | "registration"
  | "assignment"
  | "confirm"
  | "recall"
  | "info"
  | null
>(null);
const busy = ref(false),
  error = ref(""),
  keep = ref(true);
const selected = ref<PickedCell[]>([]),
  assignment = ref("OFF");
const focus = ref<PickedCell>(),
  file = ref<HTMLInputElement>();
const assignmentNote = ref("");
const needsNote = computed(() => ["CT", "DT"].includes(assignment.value));
const active = computed(() => !!board.value?.version_id);
const canSwap = computed(
  () =>
    active.value &&
    state.user?.role !== "viewer" &&
    (!proposed || (board.value!.temporary && !board.value!.published)),
);
const canRegister = computed(
  () =>
    active.value &&
    proposed &&
    !board.value!.published &&
    state.user?.role !== "viewer" &&
    (board.value!.opened || admin.value),
);
const url = computed(() => "/operations/" + state.month);
const path = computed(() => url.value + "/" + props.channel);
const name = (i: number) =>
  board.value?.employees?.find((e) => e.id === i)?.name || String(i);
const registrations = computed(() =>
  registrationCells(board.value?.registrations || []),
);
const keys = computed(() => selected.value.map(key));
const choices = ref<Record<string, string>>({});
const pairs = computed(() => {
  const data = board.value!;
  const code = (c: PickedCell) => data.schedule[c.day][c.employee_id];
  const label = (c: PickedCell) =>
    name(c.employee_id) + " (" + c.day.slice(-2) + " · " + code(c) + ")";
  return selected.value
    .filter((_, i) => i % 2 === 0)
    .map((a, i) => {
      const b = selected.value[2 * i + 1];
      const id = key(a) + "/" + (b ? key(b) : "");
      const options =
        b && a.day === b.day
          ? data.alternatives[code(a) + "|" + code(b)]
          : null;
      return {
        a,
        b,
        id,
        options,
        label: label(a) + (b ? " ⇄ " + label(b) : ""),
      };
    });
});
function optionText(a: PickedCell, b: PickedCell, left: string, right: string) {
  if ([left, right].includes("1,3"))
    return "Gộp cho " + name(left === "1,3" ? a.employee_id : b.employee_id);
  const recipient =
    board.value!.schedule[a.day][a.employee_id] === "OFF" ? a : b;
  return (
    "Chuyển ca " +
    (recipient === a ? left : right) +
    " cho " +
    name(recipient.employee_id)
  );
}
const preview = ref<Preview>(),
  title = ref("");
const baselineLabel = computed(() =>
  !proposed
    ? "lúc công bố"
    : board.value?.imported
      ? "bản lãnh đạo"
      : "lúc công bố tạm",
);
const hints = computed(() => {
  const out = { ...registrations.value.hints };
  for (const [k, note] of Object.entries(board.value?.notes || {})) {
    const [day, id] = k.split(":");
    out[k] = codeText(board.value?.schedule[day]?.[Number(id)]) + " · " + note;
  }
  for (const [k, x] of Object.entries(board.value?.changed || {})) {
    const [d, id] = k.split(":");
    out[k] = [
      baselineLabel.value.charAt(0).toUpperCase() +
        baselineLabel.value.slice(1) +
        " · " +
        (codeText(x.old) || "OFF"),
      "Hiện tại · " +
        (codeText(board.value?.schedule[d]?.[Number(id)]) || "OFF"),
      x.actor + " · " + dateText(x.stamp),
      out[k],
    ]
      .filter(Boolean)
      .join("\n");
  }
  return out;
});
const overlay = computed(() =>
  proposed && board.value && (!board.value.temporary || board.value.stale)
    ? registrations.value.overlay
    : undefined,
);
const status = computed(() =>
  !active.value
    ? "Chưa công bố"
    : !proposed
      ? "Đã công bố"
      : board.value!.published
        ? "Đã công bố chính thức"
        : board.value!.imported
          ? "Đã nhập lịch lãnh đạo"
          : board.value!.temporary
            ? "Đã công bố tạm"
            : "Lịch nền",
);
let token = 0,
  timer: number | undefined,
  ready = false;
function clear() {
  dialog.value = null;
  error.value = "";
  mode.value = null;
  selected.value = [];
  choices.value = {};
  focus.value = undefined;
  preview.value = undefined;
}
async function load() {
  const id = ++token;
  try {
    const res = await api<Board>(path.value);
    if (id === token) {
      board.value = res;
      state.connected = true;
    }
  } catch (e) {
    if (id === token) {
      board.value = undefined;
      fail(e);
    }
  }
}
async function refresh() {
  clear();
  await poll();
  await load();
}
async function poll() {
  if (busy.value || dialog.value || mode.value) return;
  try {
    const next = await api<Index>("/operations/index");
    if (!ready || dialog.value || mode.value || busy.value) return;
    const old = index.value;
    index.value = next;
    state.connected = true;
    state.today = next.today;
    if (
      !proposed &&
      next.latest &&
      old?.latest !== next.latest &&
      state.month !== next.latest
    ) {
      selectMonth(next.latest);
    } else if (!old || next.stamp !== old.stamp || next.today !== old.today)
      await load();
  } catch (e) {
    state.connected = false;
    if (!index.value) fail(e);
  }
}
onMounted(async () => {
  ready = true;
  timer = window.setInterval(poll, 5000);
  await poll();
});
onBeforeUnmount(() => {
  ready = false;
  token++;
  clearInterval(timer);
});
watch(
  () => state.month,
  () => {
    clear();
    board.value = undefined;
    if (ready) load();
  },
);
function choose(person: Person, day: string, code?: string) {
  const cell = { day, employee_id: person.id };
  if (mode.value === "swap") {
    if (!admin.value && day < board.value!.today)
      return notify("Chỉ quản lý được sửa ngày đã qua.", true);
    if (!board.value!.swappable.includes(code || ""))
      return notify("Chọn ca 1, 2, 3, 1,3 hoặc ngày nghỉ.", true);
    const idx = keys.value.indexOf(key(cell));
    if (idx >= 0) {
      selected.value.splice(idx, 1);
      for (const id in choices.value)
        if (!pairs.value.some((pair) => pair.id === id))
          delete choices.value[id];
    } else {
      if (
        selected.value.length % 2 &&
        selected.value.at(-1)?.employee_id === person.id
      )
        return notify("Hãy chọn hai người khác nhau.", true);
      selected.value.push(cell);
    }
    return;
  }
  focus.value = cell;
  if (mode.value === "edit") {
    assignment.value = code || "OFF";
    assignmentNote.value = board.value?.notes?.[key(cell)] || "";
    dialog.value = "assignment";
    return;
  }
  if (
    canRegister.value &&
    (!board.value?.temporary || mode.value === "register") &&
    (admin.value || person.id === state.user?.employee_id)
  ) {
    dialog.value = "registration";
    return;
  }
  dialog.value = "info";
}
function setMode(m: typeof mode.value) {
  clear();
  mode.value = m;
}
let commit: (accept: boolean) => Promise<unknown>;
async function review(
  label: string,
  perform: (preview: boolean, accept: boolean) => Promise<Preview>,
) {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    const source = path.value;
    const result = await perform(true, false);
    if (!ready || source !== path.value) return;
    preview.value = result;
    title.value = label;
    commit = (accept) => perform(false, accept);
    dialog.value = "confirm";
  } catch (e) {
    fail(e);
  } finally {
    busy.value = false;
  }
}
async function save(fn: () => Promise<unknown>, msg: string) {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    await fn();
    clear();
    notify(msg);
    if (ready && state.page === (proposed ? "proposed" : "schedule"))
      await load();
  } catch (e) {
    error.value = (e as Error).message;
    if (!dialog.value) fail(e);
  } finally {
    busy.value = false;
  }
}
function edit(body: object, label: string) {
  const revision = board.value!.revision;
  const endpoint = path.value + "/edit";
  review(label, (preview, accept) =>
    api(endpoint, "POST", { ...body, revision, preview, accept }),
  );
}
function exchange() {
  const payload = pairs.value.map(({ a, b, id }) =>
    choices.value[id] ? [a, b, choices.value[id]] : [a, b],
  );
  edit({ pairs: payload }, "Xác nhận đổi ca");
}
function publish() {
  const revision = board.value!.revision,
    endpoint = url.value + "/publish";
  review("Công bố chính thức", async (preview, accept) => {
    const checks = await api<Checks>(endpoint, "POST", {
      revision,
      preview,
      accept,
    });
    if (!preview && ready) navigate("schedule");
    return { changes: [], checks };
  });
}
function upload(event: Event) {
  const input = event.target as HTMLInputElement;
  const chosen = input.files?.[0];
  input.value = "";
  if (!chosen) return;
  const endpoint =
    url.value +
    "/import?filename=" +
    encodeURIComponent(chosen.name) +
    "&revision=" +
    board.value!.revision;
  review("Nhập lịch lãnh đạo · " + chosen.name, (preview, accept) =>
    uploadFile(endpoint + "&preview=" + preview + "&accept=" + accept, chosen),
  );
}
function decide(id: number, approve: boolean) {
  const endpoint = path.value + "/requests/" + id;
  if (approve) {
    review("Xác nhận đề nghị đổi ca", (preview, accept) =>
      api(endpoint, "POST", { approve, accept, preview }),
    );
  } else if (window.confirm("Hủy đề nghị đổi ca này?")) {
    save(() => api(endpoint, "POST", { approve }), "Đã hủy đề nghị.");
  }
}
function confirmReview(accept: boolean) {
  const pending = preview.value?.waiting?.length;
  save(
    () => commit(accept),
    pending ? "Đang chờ xác nhận đổi ca." : "Đã cập nhật lịch.",
  );
}
</script>
<template>
  <section class="page calendar-board">
    <div class="panel schedule-panel">
      <div class="panel-toolbar board-month">
        <h2>{{ proposed ? "Lịch dự kiến" : "Lịch chính thức" }}</h2>
        <MonthPicker all-years />
        <button
          v-if="!proposed"
          class="button today-link"
          aria-label="Tháng hiện tại"
          :disabled="
            !state.years.some((y) => y.year === Number(state.today.slice(0, 4)))
          "
          @click="selectMonth(state.today.slice(0, 7))"
        >
          <CalendarDays :size="15" /><span>Tháng hiện tại</span>
        </button>
        <span :class="['badge', active ? 'approved' : 'draft']">{{
          status
        }}</span>
        <button
          v-if="admin && proposed && index"
          class="button push-right"
          @click="dialog = 'windows'"
        >
          Quản lý đăng ký
        </button>
      </div>
      <div v-if="!board" class="loading-bar"></div>
      <div v-else-if="!active" class="empty-state">
        {{
          proposed
            ? "Chưa có lịch nền cho tháng này."
            : "Tháng này chưa được công bố lịch chính thức."
        }}
      </div>
      <template v-else>
        <div class="panel-toolbar board-actions">
          <template v-if="proposed">
            <span v-if="!board.published" class="muted"
              >{{
                board.opened
                  ? "Đang mở đăng ký"
                  : admin
                    ? "Đã đóng · chỉ quản lý được đăng ký"
                    : "Đã đóng đăng ký"
              }}
              {{ board.deadline ? " · Hạn " + board.deadline : "" }} ·
              {{ board.registrations.length }} ô</span
            >
            <button
              v-if="canRegister"
              class="button"
              @click="setMode('register')"
            >
              Đăng ký
            </button></template
          >
          <button v-if="canSwap" class="button" @click="setMode('swap')">
            <ArrowRightLeft :size="15" />Đổi ca
          </button>
          <button
            v-if="admin && canSwap"
            class="button"
            @click="setMode('edit')"
          >
            Sửa ô
          </button>
          <button class="button" @click="dialog = 'history'">
            <History :size="15" />Lịch sử
          </button>
          <a class="button" :href="'/api' + path + '/export'"
            ><Download :size="15" />Xuất Excel</a
          >
          <button
            class="button legend-toggle"
            :aria-expanded="showLegend"
            aria-controls="board-legend"
            @click="showLegend = !showLegend"
          >
            Chú thích <ChevronDown :size="14" />
          </button>
          <template v-if="proposed && admin && board.temporary">
            <template v-if="!board.published">
              <input
                type="file"
                hidden
                ref="file"
                accept=".xlsx"
                @change="upload"
              />
              <button class="button push-right" @click="file?.click()">
                <Upload :size="15" />Nhập lịch lãnh đạo
              </button>
              <button
                class="button primary"
                :disabled="busy || board.stale"
                @click="publish"
              >
                <Send :size="15" />Công bố chính thức
              </button>
            </template>
            <button
              v-else
              class="button danger push-right"
              @click="
                keep = true;
                dialog = 'recall';
              "
            >
              Thu hồi công bố
            </button>
          </template>
        </div>
        <div v-if="board.stale" class="inline-note warning-note">
          Có đăng ký mới chưa được xử lý. Cần chạy lại Repair trước khi công bố.
        </div>
        <div v-if="mode" class="panel-toolbar op-select">
          <span>{{
            mode === "swap"
              ? "Chọn từng cặp ô cần đổi, kể cả khác ngày trong tháng."
              : mode === "edit"
                ? "Chọn ô lịch để sửa mã."
                : "Chọn ngày bắt đầu trên hàng của điều độ viên."
          }}</span>
          <button
            v-if="mode === 'swap'"
            :disabled="!selected.length || selected.length % 2 !== 0 || busy"
            class="button primary"
            @click="exchange"
          >
            Xem trước · {{ selected.length }} ô
          </button>
          <button class="button" @click="clear">Hủy chọn</button>
          <div v-if="selected.length" class="op-pairs">
            <div v-for="pair in pairs" :key="pair.id" class="swap-pair">
              <span>{{ pair.label }}</span>
              <div
                v-if="pair.options"
                class="swap-options"
                role="radiogroup"
                :aria-label="pair.label"
              >
                <label
                  ><input
                    type="radio"
                    :name="pair.id"
                    :checked="!choices[pair.id]"
                    @change="delete choices[pair.id]"
                  />Đổi nguyên ô</label
                >
                <label v-for="(right, left) in pair.options" :key="left">
                  <input
                    type="radio"
                    :name="pair.id"
                    v-model="choices[pair.id]"
                    :value="left"
                  />
                  {{ optionText(pair.a, pair.b, left, right) }}
                </label>
              </div>
            </div>
          </div>
        </div>
        <div v-if="board.pending.length" class="op-pad">
          <div v-for="p in board.pending" :key="p.id" class="op-entry">
            <b>{{ p.actor }} đề nghị đổi ca</b> · Chờ
            {{ p.waiting.map(name).join(", ") }}
            <ChangeList :board="board" :items="p.changes" />
            <button
              v-if="p.waiting.includes(state.user?.employee_id || 0)"
              class="button primary"
              @click="decide(p.id, true)"
            >
              Đồng ý
            </button>
            <button
              v-if="
                admin ||
                p.actor === state.user?.username ||
                p.waiting.includes(state.user?.employee_id || 0)
              "
              class="button"
              @click="decide(p.id, false)"
            >
              Từ chối / hủy
            </button>
          </div>
        </div>
        <div
          id="board-legend"
          class="table-toolbar"
          :class="{ folded: !showLegend }"
        >
          <ShiftLegend /><span v-if="canSwap">1,3 · Đêm + Chiều</span
          ><span v-if="!proposed || board.temporary" class="op-legend"
            >Đã đổi so với {{ baselineLabel }}</span
          >
        </div>
        <ScheduleGrid
          :data="board"
          :selected="keys"
          :hints="hints"
          :overlay="overlay"
          editable
          @cell="choose"
        />
        <details v-if="board.checks?.issues.length" class="op-pad">
          <summary>
            {{ board.checks.issues.length }} lưu ý kiểm tra lịch
          </summary>
          <p v-for="x in board.checks.issues">
            {{ x.day }} {{ x.shift ? "· Ca " + x.shift : "" }} · {{ x.message }}
          </p>
        </details>
        <div v-if="board.history.length" class="panel-footer">
          Cập nhật {{ dateText(board.history[0].stamp) }} ·
          {{ board.history[0].actor }} · {{ board.history[0].action }}
        </div>
      </template>
    </div>
    <template v-if="board">
      <WindowsDialog
        v-if="dialog === 'windows' && index"
        :index="index"
        @close="clear"
        @saved="refresh"
      />
      <RegistrationDialog
        v-if="dialog === 'registration' && focus"
        :board="board"
        :cell="focus"
        @close="clear"
        @saved="refresh"
      />
      <Modal
        v-if="dialog === 'info' && focus"
        :title="name(focus.employee_id) + ' · ' + focus.day"
        @close="clear"
      >
        <p class="op-pre">
          {{
            hints[key(focus)] ||
            codeLabels[board.schedule[focus.day][focus.employee_id]]
          }}
        </p>
        <button
          v-if="
            canSwap &&
            board.swappable.includes(
              board.schedule[focus.day][focus.employee_id],
            ) &&
            (admin || focus.day >= board.today)
          "
          class="button primary"
          @click="
            dialog = null;
            mode = 'swap';
            selected = [focus];
          "
        >
          Bắt đầu đổi ca
        </button>
      </Modal>
      <Modal
        v-if="dialog === 'assignment' && focus"
        :title="name(focus.employee_id) + ' · ' + focus.day"
        @close="clear"
      >
        <label
          >Mã ca<select
            v-model="assignment"
            @change="
              assignmentNote =
                assignment === board.schedule[focus.day][focus.employee_id]
                  ? board.notes?.[key(focus)] || ''
                  : ''
            "
          >
            <option v-for="(label, c) in codeLabels" :value="c">
              {{ codeText(c) || "OFF" }} · {{ label }}
            </option>
          </select></label
        >
        <label v-if="needsNote">
          {{ assignment === "CT" ? "Nội dung công tác" : "Nội dung đào tạo" }} *
          <input
            v-model="assignmentNote"
            required
            maxlength="300"
            placeholder="Nhập nội dung"
          />
        </label>
        <div class="dialog-footer">
          <button
            class="button primary"
            :disabled="needsNote && !assignmentNote.trim()"
            @click="
              edit(
                {
                  cells: [
                    {
                      ...focus,
                      code: assignment,
                      note: needsNote ? assignmentNote.trim() : '',
                    },
                  ],
                },
                'Sửa lịch',
              )
            "
          >
            Kiểm tra thay đổi
          </button>
        </div>
      </Modal>
      <HistoryDialog
        v-if="dialog === 'history'"
        :board="board"
        :can-swap="canSwap"
        @close="clear"
        @undo="edit({ undo: $event }, 'Hoàn tác')"
      />
      <Modal
        v-if="dialog === 'recall'"
        title="Thu hồi công bố chính thức"
        @close="clear"
      >
        <p>
          Tháng {{ state.month }} sẽ trở lại Lịch dự kiến. Mọi phiên bản được
          giữ trong lịch sử.
        </p>
        <label class="checkbox-line"
          ><input type="radio" :value="true" v-model="keep" />Giữ toàn bộ thay
          đổi hiện hành</label
        >
        <label class="checkbox-line"
          ><input type="radio" :value="false" v-model="keep" />Khôi phục lịch
          lúc công bố</label
        >
        <p v-if="error" class="error-message">{{ error }}</p>
        <div class="dialog-footer">
          <button
            class="button danger"
            :disabled="busy"
            @click="
              save(
                () =>
                  api(url + '/recall', 'POST', {
                    revision: board!.revision,
                    keep,
                  }),
                'Đã thu hồi công bố.',
              )
            "
          >
            Xác nhận thu hồi
          </button>
        </div>
      </Modal>
      <ReviewDialog
        v-if="dialog === 'confirm' && preview"
        :title="title"
        :board="board"
        :preview="preview"
        :error="error"
        :busy="busy"
        @close="clear"
        @confirm="confirmReview"
      />
    </template>
  </section>
</template>

<style scoped>
.swap-pair,
.swap-options {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}
.swap-options label {
  flex-direction: row;
  align-items: center;
  margin: 0;
  min-height: 36px;
  font-size: inherit;
  gap: 5px;
  cursor: pointer;
  padding: 6px 9px;
  border-radius: 6px;
  background: white;
  border: 1px solid var(--line);
}
.swap-options label:has(:checked) {
  border-color: var(--primary);
  font-weight: 600;
}
@media (max-width: 900px) {
  .op-pairs:has(.swap-options) {
    max-height: 32dvh;
  }
}
</style>
