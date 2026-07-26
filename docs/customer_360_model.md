# Customer 360 Model

Customer Dataset giữ một dòng canonical cho mỗi `Customer.id` được chấp nhận. Profile Sprint 1 giữ `id`, `full_name`, `email`, `phone`, `gender`, `birthday`, `status` và `created_at`.

`gender` và `birthday` **có sẵn** trong contract Team A, ánh xạ từ `CustomerRead.gender` và `CustomerRead.date_of_birth`. Hai field này luôn xuất hiện trong response nhưng nullable, nên profile giữ `null` khi nguồn trả `null` — không phải vì contract thiếu field. Kiểu dữ liệu, khả năng null và ánh xạ field đầy đủ: [Team A Contract và Data Dictionary](sprint1/team_a_contract_data_dictionary.md).

Customer Feature Dataset giữ metrics dẫn xuất và không thay đổi canonical customer ID.
