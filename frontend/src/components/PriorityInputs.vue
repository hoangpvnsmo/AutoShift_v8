<script setup lang="ts">
import { ref, onMounted } from "vue";
import { api } from "../api";
import { fail, notify } from "../state";
import { Trash2, Plus, Save } from "lucide-vue-next";
const props = defineProps<{ year: number }>();
const path = "/years/" + props.year + "/priority-inputs";
type Person = { id: number; name: string };
type Inputs = {
  revision: number;
  announced_days: string[];
  preferences: {
    day: string;
    employee_id: number;
    kind: string;
    code: string;
    weight: number;
  }[];
  planned_use: { month: string; employee_id: number; minutes: number }[];
};
const people = ref<Person[]>([]);
const data = ref<Inputs>();
const active = ref("days");
const day = ref(""),
  month = ref(""),
  employee = ref(0),
  code = ref("OFF"),
  kind = ref("PREFER"),
  weight = ref(1),
  minutes = ref(480);
const saving = ref(false),
  dirty = ref(false);
const names: Record<string, string> = {
  OFF: "Nghỉ",
  WORK: "Đi làm",
  "1": "Ca 1",
  "2": "Ca 2",
  "3": "Ca 3",
};
const who = (id: number) =>
  people.value.find((p) => p.id === id)?.name || "#" + id;
onMounted(async () => {
  try {
    const result = await api<{ data: Inputs; people: Person[] }>(path);
    data.value = result.data;
    people.value = result.people;
    employee.value = people.value[0]?.id || 0;
  } catch (e) {
    fail(e);
  }
});
function add() {
  const a = data.value;
  if (!a) return;
  const id = employee.value;
  if (active.value === "days") {
    if (a.announced_days.includes(day.value))
      return notify("Ngày này đã được chọn.", true);
    a.announced_days.push(day.value);
    a.announced_days.sort();
  } else if (active.value === "prefs") {
    if (
      a.preferences.some(
        (p) =>
          p.day === day.value && p.employee_id === id && p.code === code.value,
      )
    )
      return notify("Nguyện vọng đã tồn tại. Xóa dòng cũ trước khi đổi.", true);
    a.preferences.push({
      day: day.value,
      employee_id: id,
      kind: kind.value,
      code: code.value,
      weight: weight.value,
    });
  } else {
    if (
      a.planned_use.some((p) => p.month === month.value && p.employee_id === id)
    )
      return notify("Đã có kế hoạch cho tháng này.", true);
    a.planned_use.push({
      month: month.value,
      employee_id: id,
      minutes: minutes.value,
    });
  }
  dirty.value = true;
}
async function save() {
  if (!data.value) return;
  saving.value = true;
  try {
    const r = await api<{ revision: number }>(path, "PUT", data.value);
    data.value.revision = r.revision;
    dirty.value = false;
    notify("Đã lưu dữ liệu ưu tiên năm " + props.year);
  } catch (e) {
    fail(e);
  } finally {
    saving.value = false;
  }
}
</script>
<template>
  <section class="panel" v-if="data">
    <div class="panel-toolbar">
      <div>
        <h2>Dữ liệu ưu tiên · {{ year }}</h2>
        <p class="form-hint">
          Lưu riêng theo năm. Chỉ các ngày trong phạm vi chạy được sử dụng.
        </p>
      </div>
      <button
        :disabled="saving || !dirty"
        class="button primary push-right"
        @click="save"
      >
        <Save :size="15" />Lưu dữ liệu năm
      </button>
    </div>
    <div class="input-body">
      <div class="toolbar">
        <button
          class="button"
          :class="{ primary: active === 'days' }"
          @click="active = 'days'"
        >
          Ngày đã công bố ({{ data.announced_days.length }})
        </button>
        <button
          class="button"
          :class="{ primary: active === 'prefs' }"
          @click="active = 'prefs'"
        >
          Nguyện vọng ({{ data.preferences.length }})
        </button>
        <button
          class="button"
          :class="{ primary: active === 'ot' }"
          @click="active = 'ot'"
        >
          OT cho Replan ({{ data.planned_use.length }})
        </button>
      </div>
      <p class="form-hint">
        {{
          active === "days"
            ? "Giữ ngày đã công bố giúp giảm số ô đổi trên những ngày này. Quy tắc khóa lịch vẫn áp dụng riêng."
            : active === "prefs"
              ? "Chọn mục tiêu Đáp ứng nguyện vọng để sử dụng các đề nghị dưới đây. Trọng số lớn hơn làm tăng mức phạt khi không đáp ứng."
              : "Số phút dự kiến dùng theo tháng là điều kiện bắt buộc của Replan, kể cả khi bỏ mục tiêu giảm công dư. Không tự duyệt nghỉ."
        }}
      </p>
      <form class="toolbar" @submit.prevent="add">
        <label v-if="active !== 'ot'"
          >Ngày
          <input
            type="date"
            v-model="day"
            required
            :min="year + '-01-01'"
            :max="year + '-12-31'"
        /></label>
        <label v-else
          >Tháng
          <input
            type="month"
            v-model="month"
            required
            :min="year + '-01'"
            :max="year + '-12'"
        /></label>
        <label v-if="active !== 'days'"
          >Điều độ viên
          <select v-model="employee" required>
            <option v-for="p in people" :key="p.id" :value="p.id">
              {{ p.id }} · {{ p.name }}
            </option>
          </select></label
        >
        <template v-if="active === 'prefs'">
          <select v-model="kind" aria-label="Loại nguyện vọng">
            <option value="PREFER">Muốn</option>
            <option value="AVOID">Tránh</option>
          </select>
          <select v-model="code" aria-label="Ca nguyện vọng">
            <option v-for="(label, key) in names" :key="key" :value="key">
              {{ label }}
            </option>
          </select>
          <label
            >Trọng số
            <input
              type="number"
              v-model.number="weight"
              min="1"
              max="100"
              required
          /></label>
        </template>
        <label v-if="active === 'ot'"
          >Phút
          <input
            type="number"
            v-model.number="minutes"
            min="1"
            max="100000"
            required
        /></label>
        <button class="button" type="submit" :disabled="saving">
          <Plus :size="14" />Thêm dòng
        </button>
      </form>
      <div class="entries" v-if="active === 'days'">
        <button
          class="button small"
          v-for="(d, i) in data.announced_days"
          :key="d"
          @click="
            data.announced_days.splice(i, 1);
            dirty = true;
          "
        >
          {{ d }}<Trash2 :size="13" />
        </button>
      </div>
      <div class="entries" v-if="active === 'prefs'">
        <button
          class="button small"
          v-for="(p, i) in data.preferences"
          :key="i"
          @click="
            data.preferences.splice(i, 1);
            dirty = true;
          "
        >
          {{ p.day }} · {{ who(p.employee_id) }} ·
          {{ p.kind === "PREFER" ? "Muốn" : "Tránh" }} {{ names[p.code] }} ×
          {{ p.weight }}<Trash2 :size="13" />
        </button>
      </div>
      <div class="entries" v-if="active === 'ot'">
        <button
          class="button small"
          v-for="(p, i) in data.planned_use"
          :key="i"
          @click="
            data.planned_use.splice(i, 1);
            dirty = true;
          "
        >
          {{ p.month }} · {{ who(p.employee_id) }} · {{ p.minutes }} phút<Trash2
            :size="13"
          />
        </button>
      </div>
      <p v-if="dirty" class="form-hint">
        Có thay đổi chưa lưu. Lưu dữ liệu năm trước khi chạy lịch.
      </p>
    </div>
  </section>
</template>
<style scoped>
.input-body {
  padding: 16px 22px;
}
.input-body .toolbar,
.entries {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  align-items: center;
}
.input-body label {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
}
.input-body input[type="number"] {
  max-width: 94px;
}
.entries {
  margin-top: 14px;
}
.form-hint {
  margin: 12px 0;
}
.entries button {
  white-space: normal;
}
</style>
