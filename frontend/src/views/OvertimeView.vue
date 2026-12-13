<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import { CirclePlus, Clock3, ListFilter, RefreshCw } from "lucide-vue-next";
import { api } from "../api";
import { admin, fail, notify, numberText, selectYear, state } from "../state";
import type { ExtraTask, PersonnelData, Person, Statistics } from "../types";
import Modal from "../components/Modal.vue";

const tasks = ref<ExtraTask[]>([]);
type ShiftOT = Pick<Statistics, "employee_id" | "name" | "shift_ot_minutes">;
const stats = ref<ShiftOT[]>([]);
const people = ref<Person[]>([]);
const dialog = ref(false);
const busy = ref(false);
const loading = ref(false);
const month = ref("");
const employee = ref(0);
const onlyExtra = ref(false);
const form = reactive({ employee_id: 0, day: "", hours: "1", description: "" });

let request = 0;
async function load() {
  const id = ++request;
  loading.value = true;
  const base = `/years/${state.year}`;
  try {
    const [rows, totals] = await Promise.all([
      api<ExtraTask[]>(base + "/tasks"),
      api<ShiftOT[]>(base + "/overtime-statistics"),
    ]);
    if (id !== request) return;
    tasks.value = rows;
    stats.value = totals;
  } catch (e) {
    if (id === request) fail(e);
  } finally {
    if (id === request) loading.value = false;
  }
}
watch(
  () => state.year,
  () => {
    month.value = "";
    employee.value = 0;
    tasks.value = [];
    stats.value = [];
    load();
  },
  { immediate: true },
);

const hours = (minutes: number) => numberText(minutes / 60) + " giờ";
const filtered = computed(() =>
  tasks.value.filter(
    (t) =>
      (!month.value || t.day.startsWith(month.value)) &&
      (!employee.value || t.employee_id === employee.value),
  ),
);
const total = computed(() =>
  filtered.value.reduce(
    (n, t) => n + (t.status === "confirmed" ? t.minutes : 0),
    0,
  ),
);

// The planner excludes part-time tasks. The overtime report includes both groups.
const annual = computed(() => {
  const rows = new Map(
    stats.value.map((s) => [
      s.employee_id,
      {
        id: s.employee_id,
        name: s.name,
        shift: s.shift_ot_minutes,
        extra: 0,
      },
    ]),
  );
  for (const t of tasks.value) {
    const row = rows.get(t.employee_id) ?? {
      id: t.employee_id,
      name: t.employee_name || "#" + t.employee_id,
      shift: 0,
      extra: 0,
    };
    if (t.status === "confirmed") row.extra += t.minutes;
    rows.set(row.id, row);
  }
  return [...rows.values()].sort((a, b) => a.id - b.id);
});
const summary = computed(() =>
  annual.value.filter(
    (r) =>
      (!employee.value || r.id === employee.value) &&
      (!onlyExtra.value || r.extra > 0),
  ),
);

function openForm() {
  const period = month.value || state.month;
  form.day = state.today.startsWith(period) ? state.today : period + "-01";
  form.employee_id =
    (admin.value && employee.value) || state.user?.employee_id || 0;
  form.hours = "1";
  form.description = "";
  dialog.value = true;
}
watch(
  () => (dialog.value && admin.value ? form.day.slice(0, 7) : ""),
  async (period, _, onCleanup) => {
    people.value = [];
    if (!period || !period.startsWith(state.year + "-")) return;
    let current = true;
    onCleanup(() => {
      current = false;
    });
    try {
      const result = await api<PersonnelData>(
        `/years/${state.year}/personnel?month=${period}`,
      );
      if (!current) return;
      people.value = result.people.filter((p) => p.role !== "INACTIVE");
      if (!people.value.some((p) => p.id === form.employee_id))
        form.employee_id = 0;
    } catch (e) {
      if (current) fail(e);
    }
  },
);
const minutes = computed(() => {
  const value = form.hours.trim().replace(",", ".");
  return /^(?:\d+|\d*\.\d+)$/.test(value) ? Math.round(Number(value) * 60) : 0;
});
const validTime = computed(() => minutes.value >= 1 && minutes.value <= 100000);
async function save() {
  if (
    busy.value ||
    !validTime.value ||
    !form.employee_id ||
    !form.description.trim()
  )
    return;
  busy.value = true;
  try {
    await api(`/years/${state.year}/tasks`, "POST", {
      employee_id: form.employee_id,
      day: form.day,
      minutes: minutes.value,
      description: form.description.trim(),
    });
    dialog.value = false;
    if (month.value) month.value = form.day.slice(0, 7);
    if (employee.value) employee.value = form.employee_id;
    notify("Đã ghi nhận " + hours(minutes.value) + " làm thêm.");
    await load();
  } catch (e) {
    fail(e);
  } finally {
    busy.value = false;
  }
}
async function status(id: number, action: "confirmed" | "cancelled") {
  if (busy.value) return;
  busy.value = true;
  try {
    await api(`/tasks/${id}/status`, "POST", { action });
    notify(
      action === "confirmed"
        ? "Đã ghi nhận giờ làm thêm."
        : "Đã hủy công việc.",
    );
    await load();
  } catch (e) {
    fail(e);
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <section class="page">
    <div class="panel">
      <div class="panel-toolbar">
        <h2>Thêm giờ</h2>
        <select
          v-if="state.years.length > 1"
          :value="state.year"
          aria-label="Chọn năm"
          @change="
            selectYear(Number(($event.target as HTMLSelectElement).value))
          "
        >
          <option v-for="y in state.years" :key="y.year" :value="y.year">
            {{ y.year }}
          </option>
        </select>
        <button class="button push-right" :disabled="loading" @click="load">
          <RefreshCw :size="15" />Làm mới
        </button>
        <button
          class="button primary"
          :disabled="busy || (!admin && !state.user?.employee_id)"
          @click="openForm"
        >
          <CirclePlus :size="16" />Nhập thêm giờ
        </button>
      </div>
      <div class="panel-toolbar">
        <ListFilter :size="16" />
        <select v-model="month" aria-label="Lọc tháng công việc">
          <option value="">Cả năm {{ state.year }}</option>
          <option
            v-for="n in 12"
            :key="n"
            :value="`${state.year}-${String(n).padStart(2, '0')}`"
          >
            Tháng {{ n }}
          </option>
        </select>
        <select v-model="employee" aria-label="Lọc điều độ viên">
          <option :value="0">Tất cả điều độ viên</option>
          <option v-for="r in annual" :key="r.id" :value="r.id">
            {{ r.id }} · {{ r.name }}
          </option>
        </select>
        <button
          v-if="month || employee"
          class="button small"
          @click="
            month = '';
            employee = 0;
          "
        >
          Xóa lọc
        </button>
        <strong class="push-right">Đã ghi nhận {{ hours(total) }}</strong>
      </div>
      <div class="table-scroll">
        <table class="data-table" :class="{ 'staff-list': !admin }">
          <thead>
            <tr>
              <th>Ngày</th>
              <th>Điều độ viên</th>
              <th>Nội dung</th>
              <th>Thời lượng</th>
              <th>Trạng thái</th>
              <th v-if="admin">Thao tác</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(t, i) in filtered" :key="t.id ?? 'source-' + i">
              <td>{{ t.day }}</td>
              <td class="task-person">
                {{ t.employee_name || "#" + t.employee_id }}
              </td>
              <td class="description-cell">{{ t.description }}</td>
              <td :title="t.minutes + ' phút'">{{ hours(t.minutes) }}</td>
              <td>
                <span
                  class="badge"
                  :class="
                    t.status === 'confirmed'
                      ? 'approved'
                      : t.status === 'draft'
                        ? 'draft'
                        : 'neutral'
                  "
                  >{{
                    t.status === "confirmed"
                      ? "Đã ghi nhận"
                      : t.status === "draft"
                        ? "Nháp cũ"
                        : "Đã hủy"
                  }}</span
                >
              </td>
              <td v-if="admin">
                <div v-if="t.id && t.status !== 'cancelled'" class="actions">
                  <button
                    v-if="t.status === 'draft'"
                    class="button small"
                    :disabled="busy"
                    @click="status(t.id, 'confirmed')"
                  >
                    Ghi nhận
                  </button>
                  <button
                    class="button small subtle danger"
                    :disabled="busy"
                    @click="status(t.id, 'cancelled')"
                  >
                    Hủy
                  </button>
                </div>
                <span v-else class="muted">{{
                  t.id ? "—" : "Nguồn Python"
                }}</span>
              </td>
            </tr>
          </tbody>
        </table>
        <div v-if="!filtered.length && !loading" class="empty-state">
          <Clock3 :size="30" />
          <h3>Không có công việc trong phạm vi đã chọn</h3>
        </div>
      </div>
    </div>
    <div class="panel">
      <div class="panel-toolbar">
        <h2>Thống kê cả năm {{ state.year }}</h2>
        <label class="checkbox-line push-right"
          ><input type="checkbox" v-model="onlyExtra" />Chỉ hiện người có giờ
          làm thêm ngoài ca</label
        >
      </div>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>Điều độ viên</th>
              <th>OT từ ca (giờ)</th>
              <th>OT ngoài giờ (giờ)</th>
              <th>Tổng OT (giờ)</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in summary" :key="r.id">
              <td>{{ r.name }}</td>
              <td>{{ numberText(r.shift / 60) }}</td>
              <td>{{ numberText(r.extra / 60) }}</td>
              <td>
                <strong>{{ numberText((r.shift + r.extra) / 60) }}</strong>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="panel-footer">
        Tổng hợp cả hai nhóm. Giờ nhập cho nhóm đi ca bán phần chỉ được ghi nhận
        tại tab này.
      </div>
    </div>
    <Modal v-if="dialog" title="Nhập thêm giờ" @close="dialog = false">
      <form @submit.prevent="save">
        <div class="form-grid">
          <label v-if="admin"
            >Điều độ viên<select v-model="form.employee_id" required>
              <option disabled :value="0">Chọn điều độ viên</option>
              <option v-for="p in people" :key="p.id" :value="p.id">
                {{ p.id }} · {{ p.name }}
              </option>
            </select></label
          >
          <label
            >Ngày thực hiện<input
              v-model="form.day"
              type="date"
              :min="state.year + '-01-01'"
              :max="state.year + '-12-31'"
              required
          /></label>
          <label
            >Thời lượng (giờ)<input
              v-model="form.hours"
              type="text"
              inputmode="decimal"
              placeholder="Ví dụ 1,5"
              required
          /></label>
        </div>
        <p class="form-hint">
          {{
            validTime
              ? "Ghi nhận " +
                minutes +
                " phút. Có thể nhập 1,5 hoặc 1.5 cho một giờ rưỡi."
              : "Nhập số giờ hợp lệ, tương ứng từ 1 đến 100.000 phút."
          }}
        </p>
        <label
          >Nội dung công việc<textarea
            v-model="form.description"
            rows="3"
            maxlength="1000"
            required
          />
        </label>
        <div class="dialog-footer">
          <button class="button" type="button" @click="dialog = false">
            Hủy
          </button>
          <button
            class="button primary"
            :disabled="
              busy ||
              !form.employee_id ||
              !validTime ||
              !form.description.trim()
            "
          >
            Lưu thêm giờ
          </button>
        </div>
      </form>
    </Modal>
  </section>
</template>

<style scoped>
.description-cell {
  overflow-wrap: anywhere;
}
@media (max-width: 600px) {
  .panel-toolbar select {
    max-width: 100%;
  }
  .staff-list thead {
    display: none;
  }
  .staff-list tbody tr {
    display: grid;
    grid-template-columns: 1fr auto auto;
    gap: 10px;
    align-items: center;
    padding: 14px;
    border-bottom: 1px solid var(--line);
  }
  .staff-list td {
    padding: 0;
    border: 0;
  }
  .staff-list .task-person {
    grid-area: 1 / 1 / 2 / -1;
    white-space: normal;
    overflow-wrap: anywhere;
    font-weight: 600;
  }
  .staff-list .description-cell {
    grid-area: 3 / 1 / 4 / -1;
    min-width: 0;
    font-weight: 600;
    white-space: normal;
  }
}
</style>
