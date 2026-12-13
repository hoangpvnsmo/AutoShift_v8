<script setup lang="ts">
import { computed } from "vue";
import { Star } from "lucide-vue-next";
import { codeText, notify, roleLabels } from "../state";
import type { MonthView, Person, Statistics } from "../types";
const props = defineProps<{
  data: MonthView;
  editable?: boolean;
  overlay?: Record<string, string | null>;
  compare?: boolean;
  selected?: string[];
  hints?: Record<string, string>;
}>();
const emit = defineEmits<{
  cell: [person: Person, day: string, code: string | undefined];
}>();
const groups = computed(() => [
  {
    name: roleLabels.SHIFT.toUpperCase(),
    people: props.data.employees.filter((p) => p.role === "SHIFT"),
  },
  {
    name: roleLabels.ADMIN.toUpperCase(),
    people: props.data.employees.filter((p) => p.role === "ADMIN"),
  },
]);
const totalLabels = ["Công", "Đêm", "Ngày", "Chiều", "Lễ"];
function totals(rows: Statistics[]) {
  return new Map(
    rows.map((r) => [
      r.employee_id,
      [
        r.basic_work,
        r.counts["1"],
        r.counts["2"],
        r.counts["3"],
        r.holiday_work,
      ],
    ]),
  );
}
const stats = computed(() => totals(props.data.statistics));
const prior = computed(() => totals(props.data.before_statistics ?? []));
const compareTotals = computed(
  () => props.compare && !!props.data.repair_job_id && prior.value.size > 0,
);
const summaries = computed(
  () =>
    new Map(
      props.data.employees.map((person) => [
        person.id,
        totalLabels.map((label, i) => {
          const before = prior.value.get(person.id)?.[i];
          const after = stats.value.get(person.id)?.[i];
          return {
            label,
            before,
            after,
            changed: before != null && after != null && before !== after,
          };
        }),
      ]),
    ),
);
const checkLabels = [
  "Phụ trách",
  "Gối ca",
  "Tổng ca 1",
  "Tổng ca 2",
  "Tổng ca 3",
];
function diagnostic(day: string, index: number) {
  const checks = props.data.checks!;
  const rule = index === 0 ? "leader" : index === 1 ? "overlap" : "staffing";
  const issues = checks.issues.filter(
    (x) =>
      x.day === day && x.rule === rule && (index < 2 || x.shift === index - 1),
  );
  const disabled = checks.rules[rule] === "off";
  return {
    status: issues.some((x) => x.level === "block")
      ? "bad"
      : issues.length
        ? "warning"
        : disabled
          ? "disabled"
          : "ok",
    value:
      index > 1
        ? checks.counts[day][index - 2]
        : disabled
          ? "–"
          : issues.length
            ? "!"
            : "✓",
    message: issues
      .map((x) => (x.shift ? "Ca " + x.shift + " · " : "") + x.message)
      .join(" · "),
  };
}
const emitCheck = (day: string, index: number) => {
  const msg = diagnostic(day, index).message;
  if (msg) notify(day + " · " + msg, true);
};

function interactive(person: Person, day: string) {
  return props.editable || !!props.hints?.[day + ":" + person.id];
}

function cell(person: Person, day: string) {
  const current = props.data.schedule[day]?.[person.id];
  const key = `${day}:${person.id}`;
  if (props.overlay && Object.hasOwn(props.overlay, key)) {
    const next = props.overlay[key];
    return {
      old: current,
      next,
      changed: next !== current,
      cancel: next === null,
    };
  }
  const old = props.compare ? props.data.before[day]?.[person.id] : current;
  return { old, next: current, changed: old !== current, cancel: false };
}
</script>
<template>
  <div class="schedule-scroll">
    <table
      class="schedule-table"
      aria-label="Bảng lịch trực theo điều độ viên và ngày"
    >
      <thead>
        <tr>
          <th class="pin id-col" rowspan="2">ID</th>
          <th class="pin name-col" rowspan="2">
            Điều độ viên
            <span class="table-subtitle"><Star :size="10" /> Phụ trách</span>
          </th>
          <th
            v-for="day in data.days"
            :key="day.date"
            :class="{ weekend: day.weekday > 4, holiday: day.holiday }"
            :title="
              [
                day.date,
                day.holiday,
                day.staffing
                  ?.map(
                    (q, idx) => `Ca ${idx + 1} · ${q.exact ?? q.minimum} người`,
                  )
                  .join(' / '),
              ]
                .filter(Boolean)
                .join(' · ')
            "
          >
            {{ day.day }}
          </th>
          <th
            v-for="(label, i) in totalLabels"
            :key="label"
            :class="{ 'total-col': i === 0 }"
            rowspan="2"
          >
            {{ label }}
          </th>
        </tr>
        <tr>
          <th
            v-for="day in data.days"
            :key="day.date"
            :class="{ weekend: day.weekday > 4, holiday: day.holiday }"
          >
            {{ ["T2", "T3", "T4", "T5", "T6", "T7", "CN"][day.weekday] }}
          </th>
        </tr>
      </thead>
      <tbody v-for="group in groups" :key="group.name">
        <tr v-if="group.people.length" class="group-row">
          <td :colspan="data.days.length + 2 + totalLabels.length">
            <div class="group-label">
              {{ group.name }} <span>· {{ group.people.length }} người</span>
            </div>
          </td>
        </tr>
        <tr
          v-for="person in group.people"
          :key="person.id"
          :class="
            person.role === 'ADMIN'
              ? 'staff-admin'
              : person.leader
                ? 'staff-leader'
                : 'staff-shift'
          "
        >
          <td class="pin id-col">{{ person.id }}</td>
          <td class="pin name-col">
            <span class="person-name" :title="person.name"
              ><Star
                v-if="person.leader"
                :size="12"
                class="leader-star"
                fill="currentColor"
              />{{ person.name }}</span
            >
          </td>
          <td
            v-for="day in data.days"
            :key="day.date"
            :class="[
              'day-cell',
              {
                'can-edit': interactive(person, day.date),
                'schedule-changed':
                  !!data.changed?.[day.date + ':' + person.id],
                'cell-picked': selected?.includes(day.date + ':' + person.id),
                weekend: day.weekday > 4 && !day.holiday,
              },
            ]"
          >
            <component
              :is="interactive(person, day.date) ? 'button' : 'div'"
              class="cell-content"
              :class="{ 'is-changed': cell(person, day.date).changed }"
              :aria-label="`${person.name}, ${day.date}, ${cell(person, day.date).changed ? 'từ ' + (cell(person, day.date).old || 'trống') + ' sang ' : ''}${cell(person, day.date).next ?? 'hủy đăng ký'}`"
              :title="hints?.[day.date + ':' + person.id]"
              @click="
                interactive(person, day.date) &&
                emit(
                  'cell',
                  person,
                  day.date,
                  data.schedule[day.date]?.[person.id],
                )
              "
            >
              <span v-if="cell(person, day.date).changed" class="old-code">{{
                codeText(cell(person, day.date).old) || "—"
              }}</span>
              <span class="new-code">{{
                cell(person, day.date).cancel
                  ? "Hủy"
                  : codeText(cell(person, day.date).next)
              }}</span>
            </component>
          </td>
          <td
            v-for="(total, i) in summaries.get(person.id)"
            :key="total.label"
            :class="{
              'total-col': i === 0,
              'repair-total': compareTotals,
              'total-changed': compareTotals && total.changed,
            }"
            :title="
              compareTotals
                ? person.name +
                  ' · ' +
                  total.label +
                  ' · Trước Repair ' +
                  (total.before ?? '—') +
                  ' · Sau Repair ' +
                  (total.after ?? '—')
                : undefined
            "
          >
            <template v-if="compareTotals">
              <span class="total-before">{{ total.before ?? "—" }}</span>
              <span class="total-after">{{ total.after ?? "—" }}</span>
            </template>
            <template v-else>{{ total.after ?? "—" }}</template>
          </td>
        </tr>
      </tbody>
      <tfoot v-if="data.checks">
        <tr v-for="(label, index) in checkLabels" :key="label">
          <th class="pin id-col"></th>
          <th class="pin name-col">{{ label }}</th>
          <td
            v-for="day in data.days"
            :key="day.date"
            :class="'op-check ' + diagnostic(day.date, index).status"
          >
            <button
              :title="diagnostic(day.date, index).message || label"
              @click="emitCheck(day.date, index)"
            >
              {{ diagnostic(day.date, index).value }}
            </button>
          </td>
          <td :colspan="totalLabels.length" aria-hidden="true"></td>
        </tr>
      </tfoot>
    </table>
  </div>
</template>

<style scoped>
.repair-total span {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 22px;
  font-size: 13px;
}
.total-before {
  color: #526779;
  border-bottom: 1px dashed #b5c7cf;
}
.total-after {
  color: #203e53;
  font-weight: 600;
}
.total-changed .total-after {
  background: #d6f3ec;
  color: #075e54;
  font-weight: 700;
  box-shadow: inset 2px 0 #309985;
}
</style>
