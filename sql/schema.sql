-- SC&SS JNU Alumni Meet Platform — Database Schema (TiDB)

CREATE TABLE IF NOT EXISTS `alumni` (
    `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
    `full_name` VARCHAR(200) NOT NULL,
    `graduation_year` SMALLINT NULL,
    `course` VARCHAR(100) NULL,
    `email` VARCHAR(255) NOT NULL UNIQUE,
    `phone` VARCHAR(30) NULL,
    `organization` VARCHAR(255) NULL,
    `designation` VARCHAR(255) NULL,
    `current_location` VARCHAR(255) NULL,
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `meets` (
    `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
    `name` VARCHAR(255) NOT NULL,
    `description` TEXT NULL,
    `event_date` DATETIME NULL,
    `venue` VARCHAR(500) NULL,
    `status` VARCHAR(30) NOT NULL DEFAULT 'planning',
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `meet_responses` (
    `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
    `meet_id` BIGINT NOT NULL,
    `alumni_id` BIGINT NOT NULL,
    `attending` BOOLEAN NOT NULL DEFAULT TRUE,
    `attendance_status` VARCHAR(20) NULL,
    `guest_count` INT NOT NULL DEFAULT 0,
    `total_attendees` INT NOT NULL DEFAULT 1,
    `suggestions` TEXT NULL,
    `submitted_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT `fk_mr_meet` FOREIGN KEY (`meet_id`) REFERENCES `meets`(`id`) ON DELETE CASCADE,
    CONSTRAINT `fk_mr_alumni` FOREIGN KEY (`alumni_id`) REFERENCES `alumni`(`id`) ON DELETE CASCADE,
    CONSTRAINT `uk_meet_alumni` UNIQUE (`meet_id`, `alumni_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `contributions` (
    `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
    `meet_id` BIGINT NOT NULL,
    `alumni_id` BIGINT NOT NULL,
    `amount` DECIMAL(12,2) NOT NULL,
    `currency` CHAR(3) NOT NULL DEFAULT 'INR',
    `transaction_reference` VARCHAR(255) NULL,
    `payment_screenshot_path` VARCHAR(1000) NULL,
    `payment_status` VARCHAR(30) NOT NULL DEFAULT 'submitted',
    `submitted_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `paid_at` DATETIME NULL,
    `verified_at` DATETIME NULL,
    `verified_by` BIGINT NULL,
    `notes` TEXT NULL,
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT `fk_contrib_meet` FOREIGN KEY (`meet_id`) REFERENCES `meets`(`id`) ON DELETE RESTRICT,
    CONSTRAINT `fk_contrib_alumni` FOREIGN KEY (`alumni_id`) REFERENCES `alumni`(`id`) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `recognition_preferences` (
    `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
    `meet_id` BIGINT NOT NULL,
    `alumni_id` BIGINT NOT NULL,
    `recognition_type` VARCHAR(50) NOT NULL DEFAULT 'name_only',
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT `fk_recog_meet` FOREIGN KEY (`meet_id`) REFERENCES `meets`(`id`) ON DELETE CASCADE,
    CONSTRAINT `fk_recog_alumni` FOREIGN KEY (`alumni_id`) REFERENCES `alumni`(`id`) ON DELETE CASCADE,
    CONSTRAINT `uk_meet_alumni_recog` UNIQUE (`meet_id`, `alumni_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `users` (
    `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
    `email` VARCHAR(255) NOT NULL UNIQUE,
    `password_hash` VARCHAR(255) NOT NULL,
    `full_name` VARCHAR(200) NOT NULL,
    `role` VARCHAR(50) NOT NULL DEFAULT 'organizer',
    `is_active` BOOLEAN NOT NULL DEFAULT TRUE,
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `audit_logs` (
    `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
    `user_id` BIGINT NULL,
    `action` VARCHAR(100) NOT NULL,
    `entity_type` VARCHAR(50) NOT NULL,
    `entity_id` BIGINT NULL,
    `old_value` TEXT NULL,
    `new_value` TEXT NULL,
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `site_sections` (
    `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
    `page` VARCHAR(50) NOT NULL,
    `section_key` VARCHAR(100) NOT NULL,
    `title` VARCHAR(255) NOT NULL,
    `category` VARCHAR(100) NOT NULL DEFAULT 'General',
    `content_type` VARCHAR(30) NOT NULL DEFAULT 'text',
    `content_value` LONGTEXT NULL,
    `default_value` LONGTEXT NULL,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    `updated_by` BIGINT NULL,
    CONSTRAINT `uk_page_section` UNIQUE (`page`, `section_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `gallery_photos` (
    `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
    `drive_file_id` VARCHAR(128) NOT NULL,
    `caption` VARCHAR(500) NULL,
    `album` VARCHAR(100) NULL,
    `is_published` BOOLEAN NOT NULL DEFAULT TRUE,
    `created_by` BIGINT NULL,
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT `uk_gallery_drive_file` UNIQUE (`drive_file_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Organizer spending for the meet (catering, mementos, venue, printing, other); amounts in INR
CREATE TABLE IF NOT EXISTS `meet_expenses` (
    `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
    `meet_id` BIGINT NOT NULL,
    `category` VARCHAR(40) NOT NULL,
    `audience` VARCHAR(20) NOT NULL DEFAULT 'alumni', -- alumni / students / teachers / all
    `description` VARCHAR(255) NOT NULL,
    `quantity` INT NULL,
    `unit_cost` DECIMAL(12, 2) NULL,
    `amount` DECIMAL(12, 2) NOT NULL,
    `vendor` VARCHAR(255) NULL,
    `paid_on` DATE NULL,
    `notes` TEXT NULL,
    `created_by` BIGINT NULL,
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY `idx_expenses_meet_category` (`meet_id`, `category`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Contributions from current students, mirrored from the students' Google Form sheet on every sync
CREATE TABLE IF NOT EXISTS `student_contributions` (
    `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
    `meet_id` BIGINT NOT NULL,
    `sheet_row` INT NULL,
    `full_name` VARCHAR(200) NOT NULL,
    `email` VARCHAR(255) NULL,
    `contact_email` VARCHAR(255) NULL,
    `enrollment_no` VARCHAR(100) NULL,
    `course` VARCHAR(100) NULL,
    `graduation_year` SMALLINT NULL,
    `amount` DECIMAL(12, 2) NOT NULL DEFAULT 0,
    `currency` CHAR(3) NOT NULL DEFAULT 'INR',
    `transaction_reference` VARCHAR(255) NULL,
    `upi_id` VARCHAR(255) NULL,
    `payment_screenshot_path` VARCHAR(1000) NULL,
    `question` TEXT NULL,
    `submitted_at` DATETIME NULL,
    `synced_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY `idx_student_contrib_meet` (`meet_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Contributions from faculty / teachers, mirrored from the faculty Google Sheet (name + amount)
CREATE TABLE IF NOT EXISTS `faculty_contributions` (
    `id` BIGINT AUTO_INCREMENT PRIMARY KEY,
    `meet_id` BIGINT NOT NULL,
    `sheet_row` INT NULL,
    `full_name` VARCHAR(200) NOT NULL,
    `amount` DECIMAL(12, 2) NOT NULL DEFAULT 0,
    `currency` CHAR(3) NOT NULL DEFAULT 'INR',
    `synced_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY `idx_faculty_contrib_meet` (`meet_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
