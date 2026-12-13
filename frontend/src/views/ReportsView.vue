<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Download, RefreshCw } from "lucide-vue-next";
import { api } from "../api";
import { codeText, fail, roleLabels, selectYear, state } from "../state";
import StatisticsTable from "../components/StatisticsTable.vue";
import type { Statistics } from "../types";

type Summary = { employee_id: number; name: string } & Record<
  string,
  number | string
>;
interface Report {
  people: { id: number; name: string }[];
  months: string[];
  annual: Statistics[];
  metrics: Record<string, string>;
  totals: Record<string, number>;
  summary: Summary[];
  details: {
    employee_id: number;
    name: string;
    start: string;
    end: string;
    days: number;
    code: string;
    note: string;
  }[];
}
const tabs = ["Tổng hợp công", "Tổng hợp CT và ĐT", "Chi tiết"];
const tab = ref(0),
  month = ref(""),
  employee = ref(""),
  group = ref(""),
  code = ref("");
const report = ref<Report>(),
  loading = ref(false);
const sort = ref(""),
  ascending = ref(false);
const path = computed(() => {
  const params = new URLSearchParams();
  if (employee.value) params.set("employee", employee.value);
  if (tab.value !== 0) {
    if (month.value) params.set("month", month.value);
    if (group.value) params.set("group", group.value);
    if (tab.value === 2 && code.value) params.set("code", code.value);
  }
  return `/years/${state.year}/reports?${params}`;
});
let request = 0;
async function load() {
  const id = ++request;
  loading.value = true;
  try {
    const data = await api<Report>(path.value);
    if (id !== request) return;
    report.value = data;
    if (month.value && !data.months.includes(`${state.year}-${month.value}`))
      month.value = "";
  } catch (e) {
    if (id === request) {
      report.value = undefined;
      fail(e);
    }
  } finally {
    if (id === request) loading.value = false;
  }
}
function reset() {
  month.value = employee.value = group.value = code.value = "";
}
watch(
  () => state.year,
  () => {
    reset();
    report.value = undefined;
  },
);
watch(path, load, { immediate: true });
function orderBy(key: string) {
  ascending.value = sort.value === key ? !ascending.value : key === "name";
  sort.value = key;
}
const rows = computed(() => {
  const data = report.value?.summary ?? [];
  const k = sort.value;
  if (!k) return data;
  return [...data].sort(
    (a, b) =>
      (ascending.value ? 1 : -1) *
      (k === "name"
        ? a.name.localeCompare(b.name, "vi")
        : Number(a[k]) - Number(b[k])),
  );
});
function inspect(id: number) {
  employee.value = String(id);
  code.value = "";
  tab.value = 2;
}
const dateLabel = (day: string) => day.split("-").reverse().join("/");
const published = computed(() =>
  report.value?.months.map((m) => m.slice(5)).join(", "),
);
</script>
<template>
  <section class="page reports">
    <div class="panel">
      <div class="panel-toolbar">
        <h2>Thống kê</h2>
        <select
          :value="state.year"
          aria-label="Năm thống kê"
          @change="
            selectYear(Number(($event.target as HTMLSelectElement).value))
          "
        >
          <option v-for="y in state.years" :key="y.year" :value="y.year">
            Năm {{ y.year }}
          </option>
        </select>
        <button class="button push-right" :disabled="loading" @click="load">
          <RefreshCw :size="15" />Làm mới
        </button>
        <a
          v-if="report && !loading"
          class="button primary"
          :href="'/api' + path + '&excel=true'"
          title="Xuất cả ba bảng"
          ><Download :size="15" />Xuất Excel</a
        >
      </div>
      <nav class="tab-bar" aria-label="Bảng thống kê">
        <button
          v-for="(label, i) in tabs"
          :key="i"
          :class="{ active: tab === i }"
          :aria-current="tab === i ? 'page' : undefined"
          @click="tab = i"
        >
          {{ label }}
        </button>
      </nav>
      <div class="panel-toolbar">
        <select v-model="employee" aria-label="Lọc điều độ viên">
          <option value="">Tất cả điều độ viên</option>
          <option v-for="p in report?.people" :key="p.id" :value="String(p.id)">
            {{ p.id }} · {{ p.name }}
          </option>
        </select>
        <template v-if="tab">
          <select v-model="month" aria-label="Tháng chính thức">
            <option value="">Cả năm</option>
            <option v-for="m in report?.months" :key="m" :value="m.slice(5)">
              Tháng {{ m.slice(5) }}
            </option>
          </select>
          <select v-model="group" aria-label="Nhóm đi ca">
            <option value="">Cả hai nhóm</option>
            <option value="SHIFT">{{ roleLabels.SHIFT }}</option>
            <option value="ADMIN">{{ roleLabels.ADMIN }}</option>
          </select>
          <select v-if="tab === 2" v-model="code" aria-label="Loại đăng ký">
            <option value="">Tất cả loại</option>
            <option v-for="c in ['CT', 'DT']" :key="c" :value="c">
              {{ codeText(c) }}
            </option>
          </select>
        </template>
        <button
          v-if="employee || (tab && (month || group || (tab === 2 && code)))"
          class="button small"
          @click="reset"
        >
          Xóa lọc
        </button>
      </div>
      <div
        v-if="loading"
        class="loading-bar"
        role="status"
        aria-label="Đang tải"
      ></div>
      <template v-else-if="report">
        <template v-if="tab === 0">
          <div class="inline-note">
            Cả năm {{ state.year }} · Dùng bản Repair đã chốt của từng tháng,
            các tháng còn lại lấy từ kế hoạch năm. Các lần đổi ca và sửa lịch
            vận hành không ảnh hưởng bảng này.
          </div>
          <StatisticsTable :rows="report.annual" />
          <div class="panel-footer">
            Q = công cơ bản + (OT ca + OT ngoài giờ của nhóm đi ca toàn phần) /
            480 phút. Công lễ đã nằm trong công cơ bản.
          </div>
        </template>
        <div v-else-if="!published" class="empty-state">
          Năm {{ state.year }} chưa có lịch chính thức.
        </div>
        <template v-else>
          <div class="inline-note">
            Lịch chính thức sau chỉnh sửa · Đã công bố
            {{ report.months.length }}/12 tháng ({{ published }}). Số ngày có
            thể khác bảng công năm.
          </div>
          <template v-if="tab === 1">
            <div class="table-scroll">
              <table class="data-table statistics-table">
                <thead>
                  <tr>
                    <th
                      v-for="(label, key) in {
                        name: 'Điều độ viên',
                        ...report.metrics,
                      }"
                      :key="key"
                      :aria-sort="
                        sort === key
                          ? ascending
                            ? 'ascending'
                            : 'descending'
                          : 'none'
                      "
                    >
                      <button class="report-link" @click="orderBy(key)">
                        {{ label }}
                        {{ sort === key ? (ascending ? "↑" : "↓") : "↕" }}
                      </button>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="r in rows" :key="r.employee_id">
                    <td>
                      <button
                        class="report-link"
                        @click="inspect(r.employee_id)"
                      >
                        {{ r.name }}
                      </button>
                    </td>
                    <td v-for="(_, k) in report.metrics" :key="k">
                      {{ r[k] }}
                    </td>
                  </tr>
                  <tr v-if="rows.length" class="total">
                    <td>Tổng</td>
                    <td v-for="(_, k) in report.metrics" :key="k">
                      {{ report.totals[k] }}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <div v-if="!rows.length" class="empty-inline">
              Không có điều độ viên trong phạm vi đã chọn.
            </div>
            <div class="panel-footer">
              Bấm tên để xem chi tiết. Các ngày liên tiếp cùng người, cùng loại
              và cùng nội dung trong phạm vi lọc được tính là một đợt.
            </div>
          </template>
          <template v-else>
            <div class="table-scroll">
              <table class="data-table">
                <thead>
                  <tr>
                    <th>Điều độ viên</th>
                    <th>Loại</th>
                    <th>Từ ngày</th>
                    <th>Đến ngày</th>
                    <th>Số ngày</th>
                    <th>Nội dung</th>
                  </tr>
                </thead>
                <tbody>
                  <tr
                    v-for="r in report.details"
                    :key="r.employee_id + '-' + r.start"
                  >
                    <td>{{ r.name }}</td>
                    <td>{{ codeText(r.code) }}</td>
                    <td>{{ dateLabel(r.start) }}</td>
                    <td>{{ dateLabel(r.end) }}</td>
                    <td>{{ r.days }}</td>
                    <td class="description-cell">
                      {{ r.note || "Chưa cập nhật" }}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <div v-if="!report.details.length" class="empty-inline">
              Không có CT hoặc ĐT phù hợp.
            </div>
            <div class="panel-footer">
              Ưu tiên nội dung quản lý nhập khi sửa ô, sau đó lấy từ đăng ký
              cùng người, ngày và loại.
            </div>
          </template>
        </template>
      </template>
    </div>
  </section>
</template>
<style scoped>
.report-link {
  background: transparent;
  border: none;
  padding: 5px 0;
  color: var(--primary);
  font-weight: 600;
  text-align: left;
}
.report-link:hover {
  text-decoration: underline;
}
.total td {
  background: var(--primary-soft);
  font-weight: 700;
}
.description-cell {
  overflow-wrap: anywhere;
}
@media (max-width: 760px) {
  .tab-bar {
    gap: 10px;
    padding: 0 8px;
    justify-content: space-between;
  }
  .tab-bar button {
    white-space: normal;
    font-size: 12px;
  }
  .reports :deep(.statistics-table :is(td, th):first-child) {
    min-width: 115px;
    max-width: 135px;
    white-space: normal;
    overflow-wrap: anywhere;
  }
  .reports :deep(.data-table :is(th, td)) {
    padding: 9px 7px;
  }
}
</style>
