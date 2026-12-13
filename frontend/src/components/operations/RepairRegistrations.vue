<script setup lang="ts">
import { computed, ref, watch } from "vue";
import type { MonthView, Person } from "../../types";
import { codeText, dateText } from "../../state";
import Modal from "../Modal.vue";
import ScheduleGrid from "../ScheduleGrid.vue";
import ShiftLegend from "../ShiftLegend.vue";
import { cellKey, registrationCells } from "./registrations";

const props = defineProps<{ data: MonthView; result: boolean }>();
const showLegend = ref(false);
const rows = computed(() => props.data.registrations);
const cells = computed(() => registrationCells(rows.value));
const counts = computed(() =>
  ["BKD", "CT", "DT"].map((code) => ({
    code,
    count: rows.value.filter((row) => row.code === code).length,
  })),
);
const names = computed(
  () => new Map(props.data.employees.map((p) => [p.id, p.name])),
);
const detail = ref<string | null>(null);
const selected = computed(() => cells.value.entries.get(detail.value || ""));
function inspect(person: Person, day: string) {
  if (!props.result) detail.value = cellKey({ day, employee_id: person.id });
}
watch(
  () => props.data.month,
  () => (detail.value = null),
);
</script>
<template>
  <div class="table-toolbar repair-registrations">
    <div class="registration-counts" aria-live="polite">
      <strong>Đăng ký · {{ rows.length }} ô</strong>
      <span v-for="item in counts" :key="item.code"
        >{{ codeText(item.code) }} {{ item.count }}</span
      >
      <button
        v-if="rows.length"
        type="button"
        class="details-link"
        @click="detail = 'all'"
      >
        Xem chi tiết
      </button>
    </div>
    <button
      class="button legend-toggle"
      :aria-expanded="showLegend"
      @click="showLegend = !showLegend"
    >
      Chú thích
    </button>
    <ShiftLegend :class="{ folded: !showLegend }" />
  </div>
  <ScheduleGrid
    v-if="data.version_id"
    :data="data"
    :compare="result"
    :hints="result ? undefined : cells.hints"
    :overlay="result ? undefined : cells.overlay"
    @cell="inspect"
  />
  <div v-else class="empty-state">Chưa có kế hoạch năm.</div>
  <Modal
    v-if="detail === 'all'"
    :title="'Đăng ký tháng ' + data.month"
    wide
    @close="detail = null"
  >
    <div v-if="rows.length" class="table-scroll">
      <table class="data-table registration-table">
        <thead>
          <tr>
            <th>Điều độ viên</th>
            <th>Ngày</th>
            <th>Loại</th>
            <th>Nội dung</th>
            <th>Người đăng ký</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="cellKey(row)">
            <td>{{ names.get(row.employee_id) || row.employee_id }}</td>
            <td>{{ row.day }}</td>
            <td>{{ codeText(row.code) }}</td>
            <td>{{ row.note || "—" }}</td>
            <td>{{ row.updated_by }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-else>Tháng này không còn đăng ký.</p>
  </Modal>
  <Modal v-else-if="detail" title="Chi tiết đăng ký" @close="detail = null">
    <template v-if="selected">
      <strong
        >{{ names.get(selected.employee_id) }} · {{ selected.day }}</strong
      >
      <p>
        Lịch nguồn
        {{
          codeText(data.schedule[selected.day]?.[selected.employee_id]) ||
          "Nghỉ"
        }}
        → {{ codeText(selected.code) }}
      </p>
      <p v-if="selected.note" class="registration-note">{{ selected.note }}</p>
      <p class="muted">
        {{ selected.updated_by }} · {{ dateText(selected.updated_at) }}
      </p>
    </template>
    <p v-else>Đăng ký đã được xóa ở Lịch dự kiến.</p>
  </Modal>
</template>
<style scoped>
.registration-counts {
  display: flex;
  align-items: center;
  gap: 8px 14px;
  flex-wrap: wrap;
  color: #425c71;
}
.registration-counts strong {
  color: #203e53;
}
.details-link {
  padding: 4px 0;
  border: none;
  background: none;
  color: var(--primary);
  font-weight: 600;
  text-decoration: underline;
  text-underline-offset: 3px;
}
.registration-note,
.registration-table td:nth-child(4) {
  white-space: normal;
  overflow-wrap: anywhere;
}
.registration-table td:nth-child(4) {
  min-width: 150px;
}
</style>
