/**
 * DSS - Digital Signature Services
 * Copyright (C) 2015 European Commission, provided under the CEF programme
 * <p>
 * This file is part of the "DSS - Digital Signature Services" project.
 * <p>
 * This library is free software; you can redistribute it and/or
 * modify it under the terms of the GNU Lesser General Public
 * License as published by the Free Software Foundation; either
 * version 2.1 of the License, or (at your option) any later version.
 * <p>
 * This library is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
 * Lesser General Public License for more details.
 * <p>
 * You should have received a copy of the GNU Lesser General Public
 * License along with this library; if not, write to the Free Software
 * Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301  USA
 */
package eu.europa.esig.dss.ws.validation.server;

import eu.europa.esig.dss.service.crl.OnlineCRLSource;
import eu.europa.esig.dss.service.ocsp.OnlineOCSPSource;
import eu.europa.esig.dss.spi.validation.CertificateVerifier;
import eu.europa.esig.dss.spi.validation.CommonCertificateVerifier;
import eu.europa.esig.dss.spi.x509.aia.DefaultAIASource;
import eu.europa.esig.dss.ws.validation.common.RemoteDocumentValidationService;
import eu.europa.esig.dss.ws.validation.rest.RestDocumentValidationServiceImpl;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/**
 * Configuration for validation services.
 * Loads European Trusted Lists at startup.
 */
@Configuration
public class ValidationServiceConfig {

	private static final Logger LOG = LoggerFactory.getLogger(ValidationServiceConfig.class);

	@Bean
	public EuropeanTrustedListsLoader europeanTrustedListsLoader() {
		EuropeanTrustedListsLoader loader = new EuropeanTrustedListsLoader();
		loader.initialize();
		return loader;
	}

	@Bean
	public CertificateVerifier certificateVerifier(EuropeanTrustedListsLoader trustedListsLoader) {
		CommonCertificateVerifier verifier = new CommonCertificateVerifier();
		if (trustedListsLoader.isInitialized()) {
			verifier.setTrustedCertSources(trustedListsLoader.getTrustedListsCertificateSource());
			LOG.info("CertificateVerifier configured with Trusted Lists: {} certificates", trustedListsLoader.getCertificateCount());
		}

		verifier.setAIASource(new DefaultAIASource());
		verifier.setOcspSource(new OnlineOCSPSource());
		verifier.setCrlSource(new OnlineCRLSource());
		LOG.info("CertificateVerifier configured with online AIA, OCSP and CRL sources");

		return verifier;
	}

	@Bean
	public RemoteDocumentValidationService remoteDocumentValidationService(CertificateVerifier certificateVerifier) {
		RemoteDocumentValidationService service = new RemoteDocumentValidationService();
		service.setVerifier(certificateVerifier);
		return service;
	}

	@Bean
	public RestDocumentValidationServiceImpl restDocumentValidationService(
			RemoteDocumentValidationService remoteDocumentValidationService) {
		RestDocumentValidationServiceImpl impl = new RestDocumentValidationServiceImpl();
		impl.setValidationService(remoteDocumentValidationService);
		return impl;
	}

	@Bean
	public ReportPdfService reportPdfService() {
		return new ReportPdfService();
	}
}
