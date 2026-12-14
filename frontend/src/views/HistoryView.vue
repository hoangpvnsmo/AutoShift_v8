<script setup lang="ts">
import ObjectiveReport from "../components/ObjectiveReport.vue";
import { ref, watch } from "vue";
import { FileCheck2, FileText, RefreshCw } from "lucide-vue-next";
import { api } from "../api";
import {
  admin,
  dateText,
  fail,
  notify,
  refreshJobs,
  showResult,
  state,
  statuses,
  workflowNames,
} from "../state";
import type { Job } from "../types";
import Modal from "../components/Modal.vue";
const events = ref<
  {
    id: number;
    created_at: string;
    actor: string;
    action: string;
    month: string | null;
    detail: string;
  }[]
>([]);
const detail = ref<Job | null>(null);
const tab = ref("runs");
const mail = ref<
  {
    event_id: number;
    status: string;
    actor: string;
    month: string;
    action: string;
    stamp: string;
    recipients: string[];
    remaining: string[];
    last_error: string;
    attempts: number;
    sent_at: string | null;
  }[]
>([]);
const delivery: Record<string, string> = {
  pending: "Chờ gửi",
  sending: "Đang gửi",
  failed: "Lỗi",
  sent: "Đã gửi",
  skipped: "Không có email",
};
async function loadMail() {
  try {
    mail.value = await api("/mail/history");
  } catch (e) {
    fail(e);
  }
}
async function retry(id: number) {
  try {
    await api(`/mail/${id}/retry`, "POST");
    notify("Đã xếp lại thư vào hàng đợi.");
    await loadMail();
  } catch (e) {
    fail(e);
  }
}
async function load() {
  if (tab.value === "mail") await loadMail();
  try {
    await refreshJobs();
    if (admin.value) events.value = await api("/events");
  } catch (e) {
    fail(e);
  }
}
watch(() => state.refresh, load, { immediate: true });
async function inspect(job: Job) {
  try {
    detail.value = await api<Job>(`/jobs/${job.id}`);
  } catch (e) {
    fail(e);
  }
}
</script>
<template>
  <section class="page">
    <div class="panel">
      <div class="tab-bar">
        <button :class="{ active: tab === 'runs' }" @click="tab = 'runs'">
          <FileCheck2 :size="16" />Các lần chạy</button
        ><button
          v-if="admin"
          :class="{ active: tab === 'events' }"
          @click="tab = 'events'"
        >
          Nhật ký thao tác
        </button>
        <button
          v-if="admin"
          :class="{ active: tab === 'mail' }"
          @click="
            tab = 'mail';
            loadMail();
          "
        >
          Email đổi ca
        </button>
        <div class="actions push-right">
          <button class="button" @click="load">
            <RefreshCw :size="16" />Làm mới
          </button>
        </div>
      </div>
      <div class="table-scroll">
        <table v-if="tab === 'runs'" class="data-table">
          <thead>
            <tr>
              <th>Lần chạy</th>
              <th>Chức năng</th>
              <th>Phạm vi</th>
              <th>Thời gian</th>
              <th>Trạng thái</th>
              <th>Áp dụng</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="job in state.jobs" :key="job.id">
              <td>#{{ job.id }}</td>
              <td>{{ workflowNames[job.workflow] }}</td>
              <td>{{ job.month || job.year }}</td>
              <td>{{ dateText(job.created_at) }}</td>
              <td>
                <span class="badge" :class="job.status">{{
                  statuses[job.status]
                }}</span>
              </td>
              <td>{{ job.applied ? "Đã áp dụng" : "Chưa áp dụng" }}</td>
              <td>
                <div v-if="admin" class="actions">
                  <button class="button small" @click="inspect(job)">
                    <FileText :size="14" />Log / kiểm tra</button
                  ><button
                    v-if="job.status === 'succeeded' && job.result_id"
                    class="button small"
                    @click="showResult(job)"
                  >
                    Xem kết quả
                  </button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
        <table v-else-if="tab === 'mail' && admin" class="data-table">
          <thead>
            <tr>
              <th>Thời gian</th>
              <th>Thao tác</th>
              <th>Người thực hiện</th>
              <th>Người nhận</th>
              <th>Trạng thái</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="m in mail" :key="m.event_id">
              <td>{{ dateText(m.stamp) }}</td>
              <td>#{{ m.event_id }} · {{ m.action }} · {{ m.month }}</td>
              <td>{{ m.actor }}</td>
              <td>
                <details v-if="m.recipients.length">
                  <summary>{{ m.recipients.length }} địa chỉ</summary>
                  <div v-for="r in m.recipients" :key="r">
                    {{ r }}{{ m.remaining.includes(r) ? " · Chưa gửi" : "" }}
                  </div>
                </details>
                <span v-else>—</span>
              </td>
              <td>
                <span
                  class="badge"
                  :class="{
                    failed: m.status === 'failed',
                    succeeded: m.status === 'sent',
                  }"
                  >{{ delivery[m.status] }}</span
                >
                {{ m.sent_at ? dateText(m.sent_at) : "" }}
                <div v-if="m.last_error">
                  {{ m.last_error }} ({{ m.attempts }} lần)
                </div>
              </td>
              <td>
                <button
                  v-if="m.status === 'failed'"
                  class="button small"
                  @click="retry(m.event_id)"
                >
                  Gửi lại
                </button>
              </td>
            </tr>
            <tr v-if="!mail.length">
              <td colspan="6">Chưa có thông báo đổi ca.</td>
            </tr>
          </tbody>
        </table>
        <table v-else class="data-table">
          <thead>
            <tr>
              <th>Thời gian</th>
              <th>Người thực hiện</th>
              <th>Thao tác</th>
              <th>Tháng</th>
              <th>Nội dung</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="event in events" :key="event.id">
              <td>{{ dateText(event.created_at) }}</td>
              <td>{{ event.actor }}</td>
              <td>{{ event.action }}</td>
              <td>{{ event.month || "—" }}</td>
              <td>{{ event.detail || "—" }}</td>
            </tr>
          </tbody>
        </table>
        <div v-if="tab === 'runs' && !state.jobs.length" class="empty-state">
          <FileCheck2 :size="34" />
          <h3>Chưa có lần chạy từ giao diện</h3>
          <p>
            Các lần chạy Annual, Repair, Balance và Replan sẽ được ghi tại đây.
          </p>
        </div>
      </div>
    </div>
    <Modal
      v-if="detail"
      :title="`Lần chạy #${detail.id} · ${workflowNames[detail.workflow]}`"
      wide
      @close="detail = null"
      ><div class="result-summary">
        <span class="badge" :class="detail.status">{{
          statuses[detail.status]
        }}</span
        ><span
          >Kiểm định:
          <strong>{{
            detail.report?.validation?.valid ? "Hợp lệ" : "Chưa có lịch hợp lệ"
          }}</strong></span
        ><span
          >Ô đổi:
          <strong>{{ detail.report?.changed_cells ?? "—" }}</strong></span
        >
      </div>
      <p v-if="detail.report?.message" class="form-hint">
        {{ detail.report.message }}
      </p>
      <a
        v-if="detail.result_id && detail.report?.stages"
        :href="'/api/jobs/' + detail.id + '/audit'"
        download
        class="button small"
        >Tải hồ sơ đối soát JSON</a
      >
      <ObjectiveReport v-if="detail.report" :report="detail.report" />
      <pre class="log-output">{{ detail.log || "Không có log." }}</pre>
      <div
        v-if="detail.result_id && detail.status === 'succeeded'"
        class="dialog-footer"
      >
        <button
          class="button primary"
          @click="
            showResult(detail);
            detail = null;
          "
        >
          Xem kết quả
        </button>
      </div></Modal
    >
  </section>
</template>
