<script setup lang="ts">
import { state, admin, navigate } from "../state";
</script>
<template>
  <section v-if="state.user" class="page">
    <div class="panel">
      <div class="panel-toolbar"><h2>Thông tin cá nhân</h2></div>
      <div class="op-pad">
        <h3>{{ state.user.name }}</h3>
        <p>Tên đăng nhập · {{ state.user.username }}</p>
        <p>Mã điều độ viên · {{ state.user.employee_id ?? "Chưa liên kết" }}</p>
        <p>
          Quyền ·
          {{
            admin
              ? "Quản lý"
              : state.user.role === "employee"
                ? "Nhân viên"
                : "Chỉ xem"
          }}
        </p>
        <button v-if="admin" class="button" @click="navigate('personnel')">
          Quản lý tài khoản
        </button>
      </div>
    </div>
  </section>
</template>
